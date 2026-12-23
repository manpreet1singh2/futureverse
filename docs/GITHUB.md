# GitHub and secrets

```bash
gh auth login                     # sign in through the browser; no token to paste
gh repo view futureverse || gh repo create futureverse --private --source . --push
```

Branch protection on private repositories needs a paid plan, so it is not enabled. On a free account, protect `main` by working in pull requests.

- Access tokens stay in `.env` on your computer. GitHub Secrets are not needed, because nothing on GitHub publishes. If you later add a workflow that needs one, use *Settings, Secrets and variables, Actions*.
- In *Settings, Billing* keep the Actions budget at $0 with "stop usage" on. Free private repositories then stop when the included minutes run out.
- `schedule.yml` and `publish.yml` are manual, need a self-hosted runner labelled `futureverse`, and do nothing until the repository variable `FUTUREVERSE_RUNNER` is `on`. GitHub announced a per-minute charge for self-hosted runners and then postponed it. The local worker avoids the question.
- Never attach a self-hosted runner to a public repository.
