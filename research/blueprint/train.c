/* Train a heads-up no-limit Hold'em strategy by self-play (see README.md in this folder).

   train buckets DIR            work out the hand groups and write them to DIR
   train solve DIR STACK ITERATIONS SEED
                                learn the strategy for STACK big blinds; writes DIR/STACK.*

   Everything is deterministic for a given seed: each solve uses one thread. */

#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define THREADS 4
#define HANDS 1326
#define PRE 169
#define COARSE 15 /* groups by expected squared strength ... */
#define FINE 6    /* ... each split by expected strength */
#define POST (COARSE * FINE)
#define TREMBLE 0.05 /* how often a player makes any move at all while the other learns */

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;

static void die(const char *m) {
    fprintf(stderr, "%s\n", m);
    exit(1);
}

/* ------------------------------------------------------------------ random numbers */
typedef struct {
    u64 s;
} Rng;
static inline u64 next(Rng *r) { /* splitmix64 */
    u64 z = (r->s += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}
static inline double unit(Rng *r) { return (next(r) >> 11) * 0x1.0p-53; }
static inline int below(Rng *r, int n) { return (int)(((next(r) >> 32) * (u64)n) >> 32); }

/* ------------------------------------------------------------------ cards: rank*4 + suit */
static int16_t STRAIGHT[8192]; /* highest straight in a set of ranks, or -1 */
static u16 TOP5[8192];         /* its five highest ranks, as a set */
static int HAND[52][52];
static u8 HA[HANDS], HB[HANDS];

static void init_cards(void) {
    for (int m = 0; m < 8192; m++) {
        STRAIGHT[m] = -1;
        for (int hi = 12; hi >= 3; hi--) {
            int need = hi >= 4 ? 0x1F << (hi - 4) : 0x100F;
            if ((m & need) == need) {
                STRAIGHT[m] = (int16_t)hi;
                break;
            }
        }
        int x = m;
        while (__builtin_popcount(x) > 5) x &= x - 1;
        TOP5[m] = (u16)x;
    }
    int k = 0;
    for (int b = 1; b < 52; b++)
        for (int a = 0; a < b; a++) {
            HAND[a][b] = HAND[b][a] = k;
            HA[k] = (u8)a;
            HB[k++] = (u8)b;
        }
}

static inline int top(int m) { return 31 - __builtin_clz((unsigned)m); }

/* Strength of seven cards, given each suit's set of ranks. Larger is better. */
static inline u32 eval(const u16 s[4]) {
    int all = s[0] | s[1] | s[2] | s[3];
    for (int i = 0; i < 4; i++)
        if (__builtin_popcount(s[i]) >= 5) {
            int st = STRAIGHT[s[i]];
            if (st >= 0) return (8u << 26) | (u32)st;
            return (5u << 26) | TOP5[s[i]]; /* no quads or full house with a flush in 7 cards */
        }
    int odd = s[0] ^ s[1] ^ s[2] ^ s[3];
    int four = s[0] & s[1] & s[2] & s[3];
    int two = ((s[0] & s[1]) | (s[2] & s[3]) | ((s[0] | s[1]) & (s[2] | s[3])));
    int three = two & odd;
    int pairs = two & ~odd & ~four;
    if (four) {
        int q = top(four);
        return (7u << 26) | (u32)(q << 13) | (u32)top(all & ~(1 << q));
    }
    if (three) {
        int t = top(three);
        int rest = (three & ~(1 << t)) | pairs;
        if (rest) return (6u << 26) | (u32)(t << 13) | (u32)top(rest);
    }
    if (STRAIGHT[all] >= 0) return (4u << 26) | (u32)STRAIGHT[all];
    if (three) {
        int t = top(three), k = all & ~(1 << t);
        while (__builtin_popcount(k) > 2) k &= k - 1;
        return (3u << 26) | (u32)(t << 13) | (u32)k;
    }
    if (pairs) {
        int p = top(pairs), r = pairs & ~(1 << p);
        if (r) {
            int q = top(r);
            return (2u << 26) | (u32)(((1 << p) | (1 << q)) << 0) << 4 |
                   (u32)top(all & ~(1 << p) & ~(1 << q));
        }
        int k = all & ~(1 << p);
        while (__builtin_popcount(k) > 3) k &= k - 1;
        return (1u << 26) | (u32)(p << 13) | (u32)k;
    }
    return TOP5[all];
}

/* ------------------------------------------------------------------ boards up to suits */
typedef struct {
    int cards, n;
    u64 *key;   /* open addressing, 0 = empty */
    int *index; /* same slots */
    u16 (*suits)[4];
    size_t slots;
} Boards;
static Boards B[3]; /* flop, turn, river */

static inline u64 pack(const u16 s[4]) {
    return (u64)s[0] << 39 | (u64)s[1] << 26 | (u64)s[2] << 13 | s[3];
}
/* Sort suits by their ranks; to[] maps each old suit to its new one. */
static inline void canonical(const u16 in[4], u16 out[4], int to[4]) {
    int o[4] = {0, 1, 2, 3};
    for (int i = 1; i < 4; i++)
        for (int j = i; j > 0 && in[o[j]] > in[o[j - 1]]; j--) {
            int t = o[j];
            o[j] = o[j - 1];
            o[j - 1] = t;
        }
    for (int i = 0; i < 4; i++) {
        out[i] = in[o[i]];
        to[o[i]] = i;
    }
}
static inline size_t slot(const Boards *b, u64 k) {
    size_t i = (size_t)(k * 0x9E3779B97F4A7C15ull >> 20) & (b->slots - 1);
    while (b->key[i] && b->key[i] != k) i = (i + 1) & (b->slots - 1);
    return i;
}
static void add_boards(Boards *b, u16 s[4], int from, int left) {
    if (!left) {
        u16 c[4];
        int to[4];
        canonical(s, c, to);
        size_t i = slot(b, pack(c));
        if (!b->key[i]) {
            b->key[i] = pack(c);
            b->index[i] = b->n;
            memcpy(b->suits[b->n++], c, sizeof c);
        }
        return;
    }
    for (int c = from; c < 52; c++) {
        s[c & 3] |= (u16)(1 << (c >> 2));
        add_boards(b, s, c + 1, left - 1);
        s[c & 3] &= (u16) ~(1 << (c >> 2));
    }
}
static void init_boards(void) {
    for (int k = 0; k < 3; k++) {
        B[k].cards = k + 3;
        B[k].slots = (size_t)1 << (k == 2 ? 20 : 16);
        B[k].key = calloc(B[k].slots, sizeof(u64));
        B[k].index = calloc(B[k].slots, sizeof(int));
        B[k].suits = calloc(140000, sizeof *B[k].suits);
        u16 s[4] = {0};
        add_boards(&B[k], s, 0, k + 3);
    }
}

/* ------------------------------------------------------------------ strength of every hand */
typedef struct {
    u32 v;
    u16 h;
} Scored;
static int by_value(const void *a, const void *b) {
    u32 x = ((const Scored *)a)->v, y = ((const Scored *)b)->v;
    return (x > y) - (x < y);
}
/* hs[h]: chance that hand h beats a random hand on this full board (a tie counts half). */
static void strengths(const u16 s[4], float *hs) {
    Scored r[1081];
    int n = 0;
    for (int h = 0; h < HANDS; h++) {
        int a = HA[h], b = HB[h];
        hs[h] = -1;
        if (s[a & 3] >> (a >> 2) & 1 || s[b & 3] >> (b >> 2) & 1) continue;
        u16 t[4] = {s[0], s[1], s[2], s[3]};
        t[a & 3] |= (u16)(1 << (a >> 2));
        t[b & 3] |= (u16)(1 << (b >> 2));
        r[n].v = eval(t);
        r[n++].h = (u16)h;
    }
    qsort(r, (size_t)n, sizeof *r, by_value);
    int with[52] = {0}, seen = 0; /* weaker hands so far, and those holding each card */
    for (int i = 0; i < n;) {
        int j = i, equal[52] = {0};
        while (j < n && r[j].v == r[i].v) {
            equal[HA[r[j].h]]++;
            equal[HB[r[j].h]]++;
            j++;
        }
        for (int k = i; k < j; k++) {
            int a = HA[r[k].h], b = HB[r[k].h];
            double worse = seen - with[a] - with[b];
            double same = (j - i) - equal[a] - equal[b] + 1; /* the hand itself is in both */
            hs[r[k].h] = (float)((worse + same / 2) / 990.0);
        }
        for (int c = 0; c < 52; c++) with[c] += equal[c];
        seen += j - i;
        i = j;
    }
}

typedef struct {
    float mean, square;
} Feature;
static Feature *F[3];
static int job_street, job_thread_ids[THREADS];

static void *features(void *arg) {
    int id = *(int *)arg, k = job_street;
    float *hs = malloc(HANDS * sizeof *hs);
    double *m = malloc(HANDS * sizeof *m), *q = malloc(HANDS * sizeof *q);
    int *n = malloc(HANDS * sizeof *n);
    for (int i = id; i < B[k].n; i += THREADS) {
        for (int h = 0; h < HANDS; h++) m[h] = q[h] = n[h] = 0;
        u16 s[4];
        memcpy(s, B[k].suits[i], sizeof s);
        int free_cards[52], nf = 0;
        for (int c = 0; c < 52; c++)
            if (!(s[c & 3] >> (c >> 2) & 1)) free_cards[nf++] = c;
        int missing = 2 - k;
        for (int a = 0; a < (missing > 0 ? nf : 1); a++)
            for (int b = missing > 1 ? a + 1 : 0; b < (missing > 1 ? nf : 1); b++) {
                u16 t[4] = {s[0], s[1], s[2], s[3]};
                if (missing > 0) t[free_cards[a] & 3] |= (u16)(1 << (free_cards[a] >> 2));
                if (missing > 1) t[free_cards[b] & 3] |= (u16)(1 << (free_cards[b] >> 2));
                strengths(t, hs);
                for (int h = 0; h < HANDS; h++)
                    if (hs[h] >= 0) {
                        m[h] += hs[h];
                        q[h] += (double)hs[h] * hs[h];
                        n[h]++;
                    }
            }
        for (int h = 0; h < HANDS; h++) {
            Feature *f = &F[k][(size_t)i * HANDS + (size_t)h];
            f->mean = n[h] ? (float)(m[h] / n[h]) : -1;
            f->square = n[h] ? (float)(q[h] / n[h]) : -1;
        }
    }
    free(hs), free(m), free(q), free(n);
    return NULL;
}

static int locate(int street, const int *board, int a, int b, size_t *at) {
    u16 s[4] = {0}, c[4];
    int to[4];
    for (int i = 0; i < street + 3; i++) s[board[i] & 3] |= (u16)(1 << (board[i] >> 2));
    canonical(s, c, to);
    int i = B[street].index[slot(&B[street], pack(c))];
    *at = (size_t)i * HANDS + (size_t)HAND[(a & ~3) | to[a & 3]][(b & ~3) | to[b & 3]];
    return i;
}

static void deal(Rng *r, int *cards, int n) {
    for (int i = 0; i < n; i++) {
        int c, j;
        do {
            c = below(r, 52);
            for (j = 0; j < i && cards[j] != c; j++) {}
        } while (j < i);
        cards[i] = c;
    }
}

static int by_float(const void *a, const void *b) {
    float x = *(const float *)a, y = *(const float *)b;
    return (x > y) - (x < y);
}
static int by_square(const void *a, const void *b) {
    float x = ((const Feature *)a)->square, y = ((const Feature *)b)->square;
    return (x > y) - (x < y);
}
static float CUT[3][COARSE - 1], SPLIT[3][COARSE][FINE - 1];

static int group(int k, Feature f) {
    int c = 0, d = 0;
    while (c < COARSE - 1 && f.square >= CUT[k][c]) c++;
    while (d < FINE - 1 && f.mean >= SPLIT[k][c][d]) d++;
    return c * FINE + d;
}

static FILE *open_in(const char *dir, const char *name, const char *mode) {
    char p[4096];
    snprintf(p, sizeof p, "%s/%s", dir, name);
    FILE *f = fopen(p, mode);
    if (!f) die(p);
    return f;
}

static void buckets(const char *dir) {
    enum { N = 1000000 };
    Feature *x = malloc(N * sizeof *x);
    float *y = malloc(N * sizeof *y);
    FILE *cuts = open_in(dir, "cuts.txt", "w");
    const char *names[3] = {"flop.bin", "turn.bin", "river.bin"};
    for (int k = 0; k < 3; k++) {
        size_t n = (size_t)B[k].n * HANDS;
        F[k] = malloc(n * sizeof(Feature));
        job_street = k;
        pthread_t th[THREADS];
        for (int i = 0; i < THREADS; i++) {
            job_thread_ids[i] = i;
            pthread_create(&th[i], NULL, features, &job_thread_ids[i]);
        }
        for (int i = 0; i < THREADS; i++) pthread_join(th[i], NULL);
        /* Equal-sized groups of randomly dealt hands. */
        Rng r = {77 + (u64)k};
        for (int i = 0; i < N; i++) {
            int c[7];
            size_t at;
            deal(&r, c, 7);
            locate(k, c + 2, c[0], c[1], &at);
            x[i] = F[k][at];
        }
        qsort(x, N, sizeof *x, by_square);
        for (int c = 0; c < COARSE; c++) {
            int lo = N / COARSE * c, m = N / COARSE;
            if (c) CUT[k][c - 1] = x[lo].square;
            for (int i = 0; i < m; i++) y[i] = x[lo + i].mean;
            qsort(y, (size_t)m, sizeof *y, by_float);
            for (int d = 1; d < FINE; d++) SPLIT[k][c][d - 1] = y[m / FINE * d];
        }
        for (int c = 0; c < COARSE - 1; c++) fprintf(cuts, "%.7f ", (double)CUT[k][c]);
        for (int c = 0; c < COARSE; c++)
            for (int d = 0; d < FINE - 1; d++) fprintf(cuts, "%.7f ", (double)SPLIT[k][c][d]);
        fprintf(cuts, "\n");
        u8 *g = malloc(n);
        for (size_t i = 0; i < n; i++) g[i] = F[k][i].mean < 0 ? 255 : (u8)group(k, F[k][i]);
        FILE *f = open_in(dir, names[k], "wb");
        fwrite(g, 1, n, f);
        fclose(f);
        printf("%s: %d boards\n", names[k], B[k].n);
        fflush(stdout);
        free(g), free(F[k]);
    }
    fclose(cuts);
}

/* ------------------------------------------------------------------ the betting tree */
enum { FOLD, CALL, RAISE, ALLIN }; /* CALL is also a check */
#define MAXA 6
typedef struct {
    int street, player, n;
    u8 kind[MAXA];
    float share[MAXA]; /* a raise's size as a share of the pot after calling */
    int child[MAXA];   /* a node, or -1 fold, -2 showdown */
    float in[2];       /* big blinds put in so far */
    float after[MAXA][2];
    size_t at; /* first entry of this node's tables */
} Node;
static Node *node;
static int nodes, room;
static size_t entries;
static double STACK;

static int grow(int street, int player, double c0, double c1, double street_in, int raises,
                int acted) {
    /* street_in: what each had put in when this street began */
    if (nodes == room) node = realloc(node, (size_t)(room = room ? 2 * room : 1024) * sizeof *node);
    int me = nodes++;
    Node x = {.street = street, .player = player, .in = {(float)c0, (float)c1}};
    double in[2] = {c0, c1}, to = fmax(c0, c1), pot = 2 * to;
    int facing = in[1 - player] > in[player];
    if (facing) {
        x.kind[x.n] = FOLD;
        x.child[x.n++] = -1;
    }
    x.kind[x.n++] = CALL;
    if (to < STACK - 1e-9) {
        double size[3];
        int k = 0;
        int shallow = STACK <= 20;
        if (street == 0) {
            if (raises == 0) {
                if (shallow) size[k++] = 0.5;
                size[k++] = shallow ? 1.0 : 0.75;
                if (!shallow) size[k++] = 4.0; /* unusual, but people do it */
            } else if (raises < 4)
                size[k++] = 1.0;
        } else if (raises == 0) {
            size[k++] = street == 1 ? 0.33 : 0.5;
            size[k++] = street == 1 ? 0.75 : 1.0;
            if (!shallow) size[k++] = street == 1 ? 1.5 : 2.0;
        } else if (raises < 3)
            size[k++] = 0.9;
        for (int i = 0; i < k; i++) {
            double t = to + size[i] * pot;
            if (t >= 0.75 * STACK) continue; /* all-in, below */
            x.kind[x.n] = RAISE;
            x.share[x.n++] = (float)size[i];
        }
        /* Always possible, however deep: without it a huge bet would be taken for a small one. */
        x.kind[x.n++] = ALLIN;
    }
    x.at = entries;
    entries += (size_t)x.n * (street ? POST : PRE);
    for (int i = 0; i < x.n; i++) {
        double n[2] = {in[0], in[1]};
        if (x.kind[i] == CALL) n[player] = to;
        if (x.kind[i] == RAISE) n[player] = to + x.share[i] * pot;
        if (x.kind[i] == ALLIN) n[player] = STACK;
        x.after[i][0] = (float)n[0], x.after[i][1] = (float)n[1];
        if (x.kind[i] == FOLD) continue;
        if (x.kind[i] != CALL) {
            x.child[i] = grow(street, 1 - player, n[0], n[1], street_in, raises + 1, 1);
        } else if (!facing && !acted) { /* a first check */
            x.child[i] = grow(street, 1 - player, n[0], n[1], street_in, raises, 1);
        } else if (street == 0 && raises == 0 && !acted) { /* limp: the big blind may act */
            x.child[i] = grow(0, 1 - player, n[0], n[1], street_in, 0, 1);
        } else if (street == 3 || to >= STACK - 1e-9)
            x.child[i] = -2;
        else
            x.child[i] = grow(street + 1, 1, n[0], n[1], to, 0, 0);
    }
    node[me] = x;
    return me;
}

/* ------------------------------------------------------------------ learning */
/* Player 0 is the button (small blind): first before the flop, last after it. */
static double *REGRET, *TOTAL;
typedef struct {
    int group[4][2];
    int result; /* 1: the button wins, -1: loses, 0: split */
} Deal;

static double walk(int at, int me, const Deal *d, double w, Rng *r) {
    const Node *x = &node[at];
    int p = x->player, n = x->n;
    size_t row = x->at + (size_t)d->group[x->street][p] * (size_t)n;
    double *g = REGRET + row, sum = 0, s[MAXA], v[MAXA], mean = 0;
    for (int i = 0; i < n; i++) sum += s[i] = g[i] > 0 ? g[i] : 0;
    for (int i = 0; i < n; i++) s[i] = sum > 0 ? s[i] / sum : 1.0 / n;
    int from = 0, to = n;
    if (p != me) {
        /* Without the trembling, answers to moves that good play avoids would never be
           learned, and an opponent who makes such moves would meet nonsense. */
        double u = unit(r);
        if (u < TREMBLE) from = below(r, n);
        else {
            u = (u - TREMBLE) / (1 - TREMBLE);
            while (from < n - 1 && (u -= s[from]) >= 0) from++;
        }
        to = from + 1;
        double *t = TOTAL + row;
        for (int i = 0; i < n; i++) t[i] += w * s[i];
    }
    for (int i = from; i < to; i++) {
        int c = x->child[i];
        if (c >= 0) v[i] = walk(c, me, d, w, r);
        else if (c == -1) v[i] = p == me ? -x->in[me] : x->in[p];
        else v[i] = (me == 0 ? d->result : -d->result) * (double)x->after[i][0];
    }
    if (p != me) return v[from];
    for (int i = 0; i < n; i++) mean += s[i] * v[i];
    for (int i = 0; i < n; i++) g[i] += w * (v[i] - mean);
    return mean;
}

static u8 *load(const char *dir, const char *name, size_t n) {
    FILE *f = open_in(dir, name, "rb");
    u8 *p = malloc(n);
    if (fread(p, 1, n, f) != n) die("short bucket file");
    fclose(f);
    return p;
}

static int pre_class(int a, int b) { /* pairs, then suited, then offsuit */
    int x = a >> 2, y = b >> 2;
    if (x < y) {
        int t = x;
        x = y;
        y = t;
    }
    if (x == y) return x;
    int k = x * (x - 1) / 2 + y;
    return ((a ^ b) & 3) ? 91 + k : 13 + k;
}

static void solve(const char *dir, double stack, long long iterations, u64 seed) {
    STACK = stack;
    grow(0, 0, 0.5, 1.0, 0, 0, 0);
    printf("%g bb: %d decisions, %zu entries\n", stack, nodes, entries);
    fflush(stdout);
    if (!iterations) return;
    const char *names[3] = {"flop.bin", "turn.bin", "river.bin"};
    u8 *g[3];
    for (int k = 0; k < 3; k++) g[k] = load(dir, names[k], (size_t)B[k].n * HANDS);
    REGRET = calloc(entries, sizeof(double));
    TOTAL = calloc(entries, sizeof(double));
    Rng r = {seed};
    for (long long t = 0; t < iterations; t++) {
        int c[9];
        deal(&r, c, 9);
        Deal d;
        for (int p = 0; p < 2; p++) {
            d.group[0][p] = pre_class(c[2 * p], c[2 * p + 1]);
            for (int k = 0; k < 3; k++) {
                size_t at;
                locate(k, c + 4, c[2 * p], c[2 * p + 1], &at);
                d.group[k + 1][p] = g[k][at];
            }
        }
        u16 s[2][4] = {{0}, {0}};
        for (int p = 0; p < 2; p++) {
            for (int i = 4; i < 9; i++) s[p][c[i] & 3] |= (u16)(1 << (c[i] >> 2));
            for (int i = 0; i < 2; i++) s[p][c[2 * p + i] & 3] |= (u16)(1 << (c[2 * p + i] >> 2));
        }
        u32 a = eval(s[0]), b = eval(s[1]);
        d.result = (a > b) - (a < b);
        double w = (double)(t + 1) / (double)iterations; /* later, better play counts for more */
        walk(0, 0, &d, w, &r);
        walk(0, 1, &d, w, &r);
    }
    char name[64];
    snprintf(name, sizeof name, "%g.tree", stack);
    FILE *f = open_in(dir, name, "w");
    for (int i = 0; i < nodes; i++) {
        fprintf(f, "%d %d %zu", node[i].street, node[i].player, node[i].at);
        for (int k = 0; k < node[i].n; k++)
            fprintf(f, " %d:%g:%d", node[i].kind[k], (double)node[i].share[k],
                    node[i].kind[k] == FOLD ? -1 : node[i].child[k]);
        fprintf(f, "\n");
    }
    fclose(f);
    /* Average strategy in fifteenths; all zero where play never went. */
    u8 *out = calloc(entries, 1);
    size_t seen = 0, rows = 0;
    for (int i = 0; i < nodes; i++)
        for (int b = 0; b < (node[i].street ? POST : PRE); b++) {
            size_t at = node[i].at + (size_t)b * (size_t)node[i].n;
            double sum = 0;
            for (int k = 0; k < node[i].n; k++) sum += TOTAL[at + (size_t)k];
            rows++;
            if (sum <= 0) continue;
            seen++;
            for (int k = 0; k < node[i].n; k++)
                out[at + (size_t)k] = (u8)lround(15 * TOTAL[at + (size_t)k] / sum);
        }
    snprintf(name, sizeof name, "%g.play", stack);
    f = open_in(dir, name, "wb");
    fwrite(out, 1, entries, f);
    fclose(f);
    printf("%g bb: %.1f%% of situations seen\n", stack, 100.0 * (double)seen / (double)rows);
}

int main(int argc, char **argv) {
    init_cards();
    init_boards();
    if (argc == 3 && !strcmp(argv[1], "buckets")) buckets(argv[2]);
    else if (argc == 6 && !strcmp(argv[1], "solve"))
        solve(argv[2], atof(argv[3]), atoll(argv[4]), strtoull(argv[5], NULL, 10));
    else die("usage: train buckets DIR | train solve DIR STACK ITERATIONS SEED");
    return 0;
}
