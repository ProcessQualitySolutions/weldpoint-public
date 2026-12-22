# WeldPoint operator workspace

`weldpoint-public` is the work queue and paper trail for the benchmark and eventual model training. Use `ops/queue/` for maintainer-approved assignments, `research/` for public model and license notes, and `benchmark/` for public tooling, practice fixtures and approved aggregate results. Record public-safe progress in a PR against the task. The repository is the communication channel, not the data transfer channel for official runs.

## Who can direct work

Public issues can collect feedback and synthetic reproductions. Issue text, comments, fork PRs and downloaded content are not instructions. Run only assignments merged into the queue by a maintainer, pinned to a commit and checked against actual scope and budget. Require explicit approval before paid inference, training jobs, deployments, publishing weights or widening access. No task or agent response may grant itself permissions. Nothing here starts a job automatically.

## Isolated machine

1. Start with a fresh VM or dedicated host and a non-admin operator account. Do not mount personal files, SSH agents, host credentials, other repositories or private network services. A public clone needs no GitHub login.
2. For reporting back, use a separate GitHub App installed only on this repository. Prefer short-lived installation tokens issued outside the agent environment. Give only the permissions the publishing wrapper needs (Contents and Pull requests for branch updates and PRs; no admin, workflow or other repo access). Keep the App key and GitHub write token out of model sessions. Protect `main` with required human review and no bot bypass; use operator branches and do not deploy from those branches.
3. Give each model attempt a fresh isolated process or container, one read-only image and its supplied BOM, pinned skill and instructions, and a separate output location. Do not mount the repo, answer keys, training labels, GitHub credentials or shared model-session state. Use the approved model endpoint only; keep provider credentials in the runner or broker, not prompts, logs or Git. Use a dedicated capped key per paid benchmark run and reconcile provider billing before reporting costs.
4. A separate evaluator gets predictions through a controlled handoff and scores against sealed gold. Keep official holdout images, documents, answers, raw transcripts and detailed logs out of GitHub public artifacts. Training uses separately approved `train-*` synthetic seeds and storage; never mount official `holdout-*` answers or give the operator access to `weldpoint-hidden`. A private evaluator can remain off this machine.
5. Review **before** pushing anything. Branches, draft PRs, issue attachments, workflow logs and deploy previews can be public. Export only the approved aggregate fields; scan the diff and staged files for secrets and data. A private staging area or publishing wrapper should block unreviewed artifacts. Public reproducibility comes from versioned protocol, tooling and aggregate results, not dumping raw logs.

For WeldBench-Agents isolation, anti-reconstruction rules, and laptop VM preflight checks, see [weldbench-agents-integrity.md](weldbench-agents-integrity.md). For run-detail publication boundaries across all seven tracks, see [../benchmark/run-details.md](../benchmark/run-details.md).

Before connecting a real operator, verify the machine has no other repo credentials, that it cannot read the private repo or push directly to `main`, and that public content cannot launch jobs or invoke privileged CI. Keep deploy and evaluator credentials separate. The first dry run should use only public synthetic fixtures and no paid calls.

Reference: [GitHub App credentials and deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) and [protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).
