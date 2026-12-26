<!-- Draft for the GitHub Release. Publish only after staging verification
(docs/operations.md, section 5). Then fill in the two bracketed places. -->

# PokerLab v0.5.0 — AI Simulation Lab

PokerLab can now answer "is this strategy better than that one?" with a designed
experiment, and it can be hosted for other people.

### Simulation Lab
- Play any of ten strategies against each other, or three to six in a round robin, from the new **Lab** tab or `python -m pokerlab.lab`
- **Duplicate dealing** plays every deal twice with the seats swapped, cancelling much of the card luck. It was worth between 1.0 and 4.9 times as many ordinary hands, depending on the pairing; the Lab reports the figure for each run.
- **95% intervals** that account for strategies that learn during a session, and corrected verdicts for tables with many comparisons
- **Reproducible:** the same configuration gives the same numbers on any machine
- A stopped run shows what happened but draws no conclusion

### How it was checked
A strategy against itself has a true result of zero. Over 200 runs per case, the 95% interval contained zero 94.0–96.5% of the time in seven of eight cases, and 91.5% for a random player with duplicate dealing at 400 hands. Details: [`docs/lab.md`](https://github.com/willwang0928/PokerLab/blob/v0.5.0/docs/lab.md).

### What it shows so far
- Intermediate beats the original v0.1 bot by 55 bb/100 (95% interval 34 to 77, 4,000 hands)
- Beginner loses to it by 84 (43 to 125, 4,000 hands)
- 4,000 hands are not enough to separate Advanced from Intermediate (+20, −19 to +60)

### Hosting
- Docker image, automatic HTTPS, private games per browser, rate limits, verified backups, rollback and monitoring: [`docs/operations.md`](https://github.com/willwang0928/PokerLab/blob/v0.5.0/docs/operations.md)
- Staging: [verified on PROVIDER and PLAN on DATE; public address, if any]

### Limitations
- Results apply to PokerLab's own strategies in heads-up play with equal, fresh stacks. They say nothing about optimal play.
- The stronger strategies are slow: 10,000 hands of Advanced against Intermediate take about ten minutes on a 4-core laptop, and a public server limits experiments to smaller ones
- Experiments are kept in memory and lost on restart (they can be recreated exactly). No accounts: progress belongs to a browser unless its key is copied.
- Server capacity has only been measured with up to 20 simulated players on a test machine [replace if measured on the real server]

### Upgrading
Saved progress from v0.4.x opens unchanged.
