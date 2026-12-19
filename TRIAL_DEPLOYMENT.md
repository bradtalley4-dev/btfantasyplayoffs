# Private staging deployment — update 148

Extract this archive and upload its files to the existing GitHub repository root, replacing matching files. Do not upload a database or credentials. Keep the existing Render staging and administrator secrets unchanged. Do not set BT_MODE=production or enable automatic statistics imports. Deploy the latest commit and wait for /healthz to return healthy.

Before starting any provider trial, log in to the staging site and Commissioner Control Center. Confirm the Live provider compatibility test panel appears. Enter season 2025, reference game 2025_19_BUF_JAX, leave provider game ID blank and mapping as {}. With no BT_BDL_API_KEY configured, Compare one game should report Missing BT_BDL_API_KEY. This checks the route without contacting the provider. Do not enter an API key in the browser or GitHub. Report the result before subscribing.

Local HTTP tests use a mocked provider workflow; real API schema, licensing, latency and cloud behavior remain unverified. The diagnostic is synchronous and long requests may time out. No official statistics are imported by this diagnostic.
