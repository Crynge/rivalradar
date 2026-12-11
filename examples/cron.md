# Running rivalradar on cron

Weekly is the sweet spot for pricing and positioning. Daily is defensible
during a launch. Hourly is rude and almost never informative — the sites you
watch are somebody's production servers, and rivalradar's rate limiting is
per run, not a licence to run constantly.

```cron
# Mondays 06:17 — snapshot, then write a dated report
17 6 * * 1  cd /home/you/rival-watch && rivalradar snapshot >> rivalradar.log 2>&1 && rivalradar diff --out "reports/$(date +\%F).md"
```

Want to be pinged only when something changed? `--exit-code` makes `diff`
exit 1 if there is at least one change:

```sh
#!/bin/sh
cd /home/you/rival-watch || exit 1
rivalradar snapshot >> rivalradar.log 2>&1
if ! rivalradar diff --exit-code --out latest.md; then
  # changes found — hand latest.md to whatever you already use:
  # mail, a Slack webhook you own, n8n, a git commit, ...
  mail -s "rivalradar: something changed" you@example.com < latest.md
fi
```

rivalradar deliberately ships no alerting SaaS and no webhook code. A
Markdown file plus an exit code composes with everything you already run.
