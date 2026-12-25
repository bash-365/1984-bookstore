# The review copy on Azure

> A temporary copy of 1984 Bookstore on one Azure machine, for looking the shop over before the production server is built: what it runs, what it costs, how to put it up, update it and take it down.

## What it is

One Ubuntu machine (`Standard_B2s`, 2 vCPU and 4 GiB) in its own resource group, running the production [compose.prod.yml](../compose.prod.yml) with production settings, and Caddy in front for TLS. Production itself is planned for the fleet's Google Cloud node ([operations.md](operations.md)); this copy rehearses the same containers, settings and migrations, not that node's network or deploy workflow.

| Piece | Where |
| --- | --- |
| The network, the machine, its address and a budget alert | `infra/azure/*.tf` (OpenTofu) |
| Docker on first boot | `infra/azure/cloud-init.yml` |
| What the review adds to `compose.prod.yml`, Caddy's rules, the script that builds and starts the shop | `infra/azure/host/` |
| The one command | `infra/azure/deploy.sh` |

The address is `https://bash365-bookstore-dev.westus2.cloudapp.azure.com`; it needs no DNS record.

**Who can see it.** The site asks for a shared password (user `review`) before anything else, and tells search engines to stay away. The cards' images and the publishers' cover art are behind it too. The API, the webhooks and the health checks skip that password: the API needs a staff session or an API key, and webhooks are signed. SSH answers only the address the plan was made from.

**What is different from production.** No Stripe or marketplace keys, so checkout is closed and nothing is listed anywhere. No mail server: mail is written to the app's log. No Ollama, so Ask, search by meaning and related books are off. The image is built on the machine from a pushed commit, because no release is on GHCR yet. There are no backups: the data is a copy.

## What it costs

About $36 a month if left on (West US 2 list prices, December 2026): the machine $30.37, its 32 GB disk $2.40, its address $3.65. Traffic is extra and small. A budget warns the subscription's owners by email at 80% of $50 spent and when $50 is forecast; it stops nothing.

## Put it up

You need `az login` as an owner of the subscription, OpenTofu, and an SSH key at `~/.ssh/id_ed25519`.

```bash
OWNER_EMAIL=you@example.com infra/azure/deploy.sh    # the plan; nothing changes
infra/azure/deploy.sh --apply                        # carries out that plan, then builds and starts the shop
```

The first run copies `bookstore.db` and the cards' images from the main checkout, imports the catalog, and makes the owner's account (the plan's `OWNER_EMAIL`, else git's `user.email`). It ends by printing the review password and the owner's first password, and by checking the public site. The owner's password is shown once. Staff must set up an authenticator app before the workbench opens, as in production.

OpenTofu's state stays in `~/.local/state/1984-bookstore/azure-dev`, outside every checkout.

## Change it and look at it

```bash
REF=feat/something infra/azure/deploy.sh --update    # run another pushed branch or commit; the data stays
infra/azure/deploy.sh --check                        # does the public site answer as it should
```

If your own address changes, SSH stops answering: make a new plan and apply it. On the machine, the shop is in `/srv/1984-bookstore`, and its commands run with `sudo docker compose -f compose.prod.yml -f compose.review.yml exec app bookstore ...`. The review password is in `gate-password` there.

## Take it down

```bash
infra/azure/deploy.sh --destroy    # the plan to remove everything
infra/azure/deploy.sh --apply
```

That deletes the machine and everything written on it, including anything reviewers entered.
