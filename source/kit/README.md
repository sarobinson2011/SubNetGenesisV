# SubNet private operator guide

The system asks how to order four jobs while meeting a deadline for the second completion. It starts with sixteen possible rules. If none explain the measurements, it considers whether a job premium moved, depends on repetition or occurs only in third position. It selects distinguishing experiments and commits the results it expects on two previously unseen mixed queues. An unsupported or ambiguous explanation gives no order. A failed challenge withdraws the proposed explanation.

A run contains eight simulated worlds. Each has 625 unseen four-job tests. The primary decision orders 0, 1, 1 and 2 with a second completion deadline of tick 4. Each job contributes (kind + 1) × completion tick to total cost. See ANCHOR.md for the exact formula and acceptance conditions.

## Ubuntu qualification

On the original Ubuntu host, use the private launch block supplied with this ZIP. It checks the external SHA-256, extracts to a new directory, verifies every member and starts one unattended worker. Use an ordinary Multipass account. The checks require Ubuntu, KVM, four CPUs, 6 GiB of available memory and 10 GiB of free storage. Host provisioning can require downloading an Ubuntu image. The VM uses four CPUs, 4 GiB RAM and an 8 GiB disk. Work inside the VM runs as ubuntu in a loopback-only network namespace. There are no published services.

Allow about 1–3 minutes with a cached image. A first image download may take longer. Keep the host awake. Ctrl+C stops the watcher only. Check status.json and runner.log in the printed workspace if the terminal closes. The ownership token, VM name, image and boot identity restrict cleanup. On failed ownership checks the host retains the instance for investigation. Preserve the original directory and return just the single archive in attach with its checksum-bearing filename, even on STOPPED. The checksum checks transfer integrity. The runner and operator are trusted for chronology.

## Use without provisioning

Extract a verified ZIP as kit in a private directory. Run these examples from the directory containing kit. They need Python 3.12 and create no VM. The local trial supports experimentation and cannot qualify an Ubuntu host.

    python3 -IB kit/subnet.py --simulate local-trial
    cat local-trial/decisions.md
    python3 -IB kit/subnet.py --evidence local-trial --jobs 3 1 0 4 --deadline 5

For an existing run, use its evidence directory in place of local-trial. Both scorers must reproduce the stored experiment before the query can use its forecasts. Choose any four kinds between 0 and 4 and a nonnegative integer deadline for job two. Each answer shows the selected order, cost, predicted completion ticks and count of feasible orders, or a reason for withholding. The query reads precommitted predictions. A custom question is exploratory and does not change the frozen experiment. The evidence directory must remain unchanged while in use.

## Independent acceptance after teardown

Start with a verified external package pin and a separate transfer digest from the operator. Set KIT_SHA and RETURN_SHA to these values and RETURN to the path of the returned file. Extract the pinned package into kit in a fresh directory. Never run code from the return. Formal uses the criteria, original inputs and received bytes only. Seal its result before comparing it with Engineering.

    python3 -IB kit/first.py SubNetGenesisV-rc1.zip "$KIT_SHA" "$RETURN" "$RETURN_SHA" sealed
    sha256sum sealed/formal.json

After recording the independent decision, run the comparison.

    python3 -IB kit/review.py SubNetGenesisV-rc1.zip "$KIT_SHA" "$RETURN" "$RETURN_SHA" comparison
    cmp sealed/formal.json comparison/score1.json
    cat comparison/comparison.json
    cat comparison/decisions.md

Require a positive empirical result, independent agreement, every negative control rejected and the scoped cleanup check. A missing or unverifiable receipt blocks acceptance. Keep all records private. A same-host result cannot establish portability to a second physical host.
