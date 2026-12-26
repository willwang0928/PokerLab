# Operating a PokerLab server

From an empty server to a password-protected staging site, then updates, rollback,
monitoring and backups. Background and design: [`deployment.md`](deployment.md).
Everything goes through one script, [`deploy/pokerlab.sh`](../deploy/pokerlab.sh).

What was tested, and what cannot be tested before there is a server, is listed at the
end.

## 1. Accounts

| Account | For | Cost |
|---|---|---|
| Hosting (see [Hosting](deployment.md#hosting)) | the server | paid |
| [healthchecks.io](https://healthchecks.io) | an email when the server stops reporting | free plan (20 checks) |
| [Backblaze B2](https://www.backblaze.com/cloud-storage) | backups outside the hosting company | first 10 GB free |

No domain is needed for staging. **Students can do all of this for $0 and without a credit
card**: follow [`azure-students.md`](azure-students.md), which refers back to this page.

## 2. Create the server

Ubuntu 24.04 LTS, 2 vCPUs, at least 2 GB of memory (1 GB works with 2 GB of swap), with your **SSH key** (not a
password). If the provider offers a network firewall, allow only TCP 22, 80, 443 and UDP
443. Then, on the server, as root (`sudo -i`):

```sh
apt update && apt -y upgrade
apt -y install git curl unattended-upgrades        # security updates install themselves
curl -fsSL https://get.docker.com | sh             # Docker Engine and Compose; starts at boot
systemctl is-enabled docker                        # must print "enabled"
adduser --disabled-password --gecos "" pokerlab
usermod -aG docker pokerlab                        # note: the docker group is as powerful as root
# Sign in with keys only (first check, in a second terminal, that your key works):
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\n' > /etc/ssh/sshd_config.d/00-keys-only.conf
sshd -t && systemctl reload ssh
```

A host firewall (`ufw`) is not needed: only SSH and Caddy listen, and Docker's published
ports bypass `ufw` anyway. After deploying, `ss -tlnp` should show only ports 22, 80 and
443 on public addresses.

## 3. Choose the address

**Staging: no domain.** `sslip.io` is a free DNS service that turns a name containing an
IP address into that address: for the server `203.0.113.7`, use
`203-0-113-7.sslip.io`. Nothing to register, and Caddy gets an ordinary certificate for
it. If Let's Encrypt refuses because too many certificates were issued for sslip.io, use
the interchangeable `203-0-113-7.nip.io`.

**Public launch: your own domain** (roughly $10–15 a year). The address then survives a
change of server, and nobody else's DNS service can take the site down. Browsers keep
progress per address, so switch *before* inviting the public: progress in a tester's
browser does not follow to a new address (the profile key can be copied across by hand).
Create an `A` record only. Do not add an `AAAA` (IPv6) record; the server publishes IPv4
only (see `compose.yaml`).

## 4. Deploy, password-protected

As the `pokerlab` user (`su - pokerlab`):

```sh
git clone https://github.com/willwang0928/PokerLab.git && cd PokerLab
./deploy/pokerlab.sh init 203-0-113-7.sslip.io   # prints the staging user and password, once
./deploy/pokerlab.sh deploy                      # builds (several minutes), waits until healthy
./deploy/pokerlab.sh check                       # "ok"
```

**What the restriction does.** Every address on the site answers `401` until the browser
has signed in; only `/api/health` (version and on/off states) is open, for monitoring.
Signing in sets a 30-day cookie. `./deploy/pokerlab.sh password` makes a new password and
signs everyone out. If the password settings are missing or `POKERLAB_ACCESS` is
misspelled, the web server refuses to start rather than opening the site.

## 5. Verify staging

- [ ] In a private window the site asks for a password; Cancel shows nothing of PokerLab.
- [ ] After signing in: the padlock is valid, a hand plays, and the coach reviews it.
- [ ] Train, Lab (a short run), History, Stats and Progress open; progress survives a reload.
- [ ] The same on a phone, over mobile data.
- [ ] `./deploy/pokerlab.sh check` prints `ok`, and monitoring (below) shows a ping.
- [ ] Stop reporting on purpose (`docker compose --env-file deploy/pokerlab.env stop app`, wait for a check): the alert email arrives. Then `... start app`.
- [ ] `sudo reboot`: the site is back within a few minutes with progress intact.
- [ ] A restore drill (below) and a rollback both work.
- [ ] The app log shows visitors' own addresses (see the end of this page).
- [ ] `python scripts/loadtest.py` numbers for this server, if you want real capacity figures.

**Going public** afterwards: set `POKERLAB_DOMAIN` (if you bought one) and
`POKERLAB_ACCESS='public'` in `deploy/pokerlab.env`, then `./deploy/pokerlab.sh deploy`.

## 6. Update and roll back

```sh
git pull && ./deploy/pokerlab.sh deploy
```

`deploy` takes a verified backup, builds an image named after the commit, starts it and
waits until every container is healthy. Live games and running experiments end; saved
progress stays. The previous image is kept:

```sh
./deploy/pokerlab.sh rollback          # the previous release; again to return
```

This takes seconds, since nothing is rebuilt. It changes the application only. If the
bad release also changed `compose.yaml` or `deploy/caddy/`, go back to those files too:
`git checkout <commit> && ./deploy/pokerlab.sh deploy` (later `git checkout main`).

**The database** is not rolled back. That is right when its format did not change. If a
newer release upgraded it, an older one refuses to open it (the site runs, saving
progress is unavailable, and `check` reports it). Then restore the backup that `deploy`
took; anything saved since is lost.

## 7. Monitoring

One script on the server and one outside service:

1. On healthchecks.io create a check: period **10 minutes**, grace **10 minutes**. Copy
   its ping address into `POKERLAB_PING_URL` in `deploy/pokerlab.env`. Your email address
   is notified by default.
2. As the `pokerlab` user, `crontab -e`:

```cron
*/10 * * * * cd $HOME/PokerLab && ./deploy/pokerlab.sh check   >/dev/null 2>&1
17 4 * * *   cd $HOME/PokerLab && ./deploy/pokerlab.sh offsite >/dev/null 2>&1
```

`check` looks at the containers, fetches the site through its public address (DNS,
certificate, Caddy, app and database), and checks disk use (85%), the age of the newest
backup and, if configured, of the newest off-site copy. If anything is wrong it reports a
failure with the reason. If the server is down, cannot reach the internet, or cron
stopped, no ping arrives and the service emails you: **within about 20 minutes**.

What it cannot see: a network problem between visitors and a server that can itself reach
the internet. If that matters, add a free outside check of
`https://<address>/api/health` (UptimeRobot's free plan checks every 5 minutes).

A container that crashes is restarted by Docker. One that hangs but does not exit is
*reported* as unhealthy, not restarted: `docker compose --env-file deploy/pokerlab.env
restart app`.

## 8. Logs and disk

| What | Bound |
|---|---|
| Container logs | 5 files × 10 MB for each of the 3 containers (150 MB) |
| Progress database | `POKERLAB_DB_MAX_MB`, 1 GB by default. When full, saving answers `503`; play goes on and browsers keep their records |
| Local backups | the newest 14, compressed (plus room for one uncompressed copy while making one) |
| Images | the running release and the previous one; `deploy` removes older ones |
| `/tmp` in containers | 64 MB |

`./deploy/pokerlab.sh status` shows releases, containers and disk. Logs:
`docker compose --env-file deploy/pokerlab.env logs --tail 100 app`.

## 9. Backups

Every day the `backup` container takes a snapshot, checks it, and test-restores it. Those
files are on the same disk as the database, so also copy them elsewhere.

**Off-site: Backblaze B2 with rclone** (free up to 10 GB; the backups are far smaller).

1. In B2, create a **private** bucket, and an application key limited to that bucket.
   In the bucket's lifecycle settings you can have old files deleted after, say, 90 days.
2. Create `deploy/rclone.conf` (ignored by git), then `chmod 600 deploy/rclone.conf`:
   ```ini
   [b2]
   type = b2
   account = <keyID>
   key = <applicationKey>
   ```
3. Set `POKERLAB_OFFSITE=b2:<bucket>/pokerlab` in `deploy/pokerlab.env` and run
   `./deploy/pokerlab.sh offsite` once. The cron line above does it daily.

It copies and never deletes, so losing files on the server does not lose them there.
A backup holds profile names, poker records and *hashes* of profile keys, not the keys.

**Restore** (practise once on staging):

```sh
c="docker compose --env-file deploy/pokerlab.env"
$c exec backup python -m pokerlab.backup list
$c stop app
$c run --rm --no-deps backup python -m pokerlab.backup restore /backups/<file>
$c start app
```

The replaced database is kept beside the new one as `*.before-restore-<time>`; delete it
when satisfied. **On a new server**: sections 2–4, then copy the file from B2 into the
volume (`$c cp <file> backup:/backups/`) and restore it as above.

## What has been tested

On 2026-12-25 and 26, in a Linux virtual machine on a laptop, at `https://localhost` with a
locally trusted certificate:

* the sign-in: 24 outside checks ([`deploy/smoke-test.sh`](../deploy/smoke-test.sh), also run
  by CI on every push) and a real browser; missing or misspelled settings keep the site
  closed;
* `deploy`, a deliberately broken release, and `rollback` (18 seconds);
* `check` with the app stopped, Caddy stopped, the disk nearly full and off-site backups
  overdue, reporting to a local stand-in for healthchecks.io;
* `offsite` with rclone copying to a second local volume;
* a crashed app being restarted, and a reboot of the virtual machine: serving again within
  20 seconds, saved progress intact.

**Not tested, because it needs the real server or accounts:** a Let's Encrypt certificate,
an `sslip.io` name, healthchecks.io and its emails, Backblaze B2, and the hosting
provider's hardware and network. One thing to check there: open the site from your phone,
then look at `docker compose --env-file deploy/pokerlab.env logs --tail 20 app`. The lines
must show your phone's public address. If they show `172.31.255.1`, all visitors share one
rate limit; do not go public before that is solved.

