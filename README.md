# SubNet Genesis V

**When a model fails, can the system work out which assumption to change?**

In this experiment a simulated queue unexpectedly charges more for some jobs. The same early measurements can support two explanations. A fee might apply when a job repeats, or only when it comes third. SubNet chooses a shorter queue that distinguishes the two. It then commits to predictions for two unseen mixed queues before using the proposed rule to recommend a job order.

## What passed

One disposable Ubuntu guest ran eight simulated worlds. Each policy received the same observations. The comparator could change which job kind carried the premium. Genesis V could also change the condition under which the premium applied.

| Outcome across the same 5,000 validation queues | Relocation only | Genesis V |
|---|---:|---:|
| Exact completion vectors | 1,250 | 2,500 |
| Forecasts with more than one possibility | 625 | 1,250 |
| Forecasts withheld | 3,125 | 1,250 |
| Issued forecasts excluding the observed vector | 0 | 0 |
| Correct orders recommended across eight worlds | 2 | 4 |

All four recommendations matched the optimum found by testing every permitted order. In two worlds the evidence could not distinguish the surviving models. One plausible correction failed both challenges. In another world no permitted rule fit. SubNet abstained in all four.

Formal sealed its first result before comparison. Two independent methods each reproduced that result twice. Both rejected all 18 altered records. The Ubuntu run took 79 seconds including scoped VM removal. The return and host material are retained privately outside this repository.

## Try it offline

Download the [qualified package](https://github.com/sarobinson2011/SubNetGenesisV/releases/tag/subnetgenesisv-v0.1.0) into a fresh directory on Linux with Python 3.12. The RC1 filename identifies the exact bytes tested on Ubuntu. A local run produces a new synthetic schedule.

```bash
set -eu
umask 077
echo '65ca402f6679a6a599f85fc21e32ed7d38d14515d337758850f75de0c92c9924  SubNetGenesisV-rc1.zip' | sha256sum --strict -c -
python3 -IB -m zipfile -e SubNetGenesisV-rc1.zip kit
python3 -IB kit/subnet.py --simulate trial
cat trial/decisions.md
python3 -IB kit/subnet.py --evidence trial --jobs 3 1 0 4 --deadline 5
```

## Rebuild and verify

Run `python3 -IB rebuild.py` at the repository root with Git and Python 3.12. The ZIP embeds its original Git identity. The script restores commit `40c04c3d4919a9acd6aadde8100045199f81fa6e` from the source bundle, checks every file against the [source mirror](source/), builds and verifies the exact release bytes. The original source README records the status at build time.

[Frozen acceptance criteria](source/kit/ANCHOR.md) · [Operator and replay guide](source/kit/README.md) · [Previous private release](https://github.com/sarobinson2011/SubNetGenesisIV/releases/tag/subnetgenesisiv-v0.1.0)

## Scope

This closes the bounded same-host experiment. It uses three predefined ways to revise a model, exact synthetic timings and a known decision objective. The question selection and choice among those revisions are autonomous. The runner and operator are trusted for the order of observations. Portability to a second physical Ubuntu host remains unqualified.
