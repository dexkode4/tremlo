# Demo video script (2:00 or less)

A shot list you can record from. Each scene has its time, what's on screen, exactly what to do, and what
to say. The spoken lines come to about 225 words (90–105 seconds at a calm pace), leaving room for clicks and pauses. Every command and
on-screen result below was checked against the current build.

## Before you record (5 minutes)

**Terminal**

- Font size 18 or more. The window should be at least 100 columns wide, so the tables don't wrap.
- From the `tremlo` folder:
  ```bash
  source .venv/bin/activate
  clear
  ```
- Type the four commands once beforehand, so you can recall each with ↑ instead of typing on camera:
  ```bash
  tremlo why "checkout 502s"
  tremlo pci
  tremlo ask "checkout is throwing 502s, what changed?"
  ls -lh data/tremlo.rl
  ```
- `.env` has your OpenAI key (`LLM_PROVIDER=openai`, `LLM_MODEL=gpt-6-luna`). Run the `ask` command once to
  check it works, which costs a fraction of a cent.

**Browser**

- Run `make web` in a second terminal, then open http://localhost:8000. Size the window to roughly
  1400 × 860.
- Click **Reset**, keep the right-hand panel open, and stay on the **Ask** tab. Reload the page if you hid
  the red incident strip, so it shows again.
- Turn off notifications (Do Not Disturb) and close other tabs.

**Recording:** any screen recorder (macOS: ⇧⌘5). Record each scene separately; joining them is easier
than one perfect take. `tremlo ask` takes a few seconds to answer, so speed that wait up or cut it in editing.

## Scenes

### 1. Hook (0:00–0:12) · Browser, overview

**On screen:** the red incident strip under the title ("checkout returns 502s: it can no longer reach
payments, since 2026-11-30 16:00 UTC"), and the whole graph, top to bottom: storefront, checkout and the
other services at the top, databases and IAM roles in the middle, firewalls and subnets below, the VPC at the
bottom. `checkout` has a pulsing red FAILING badge. A small legend in the bottom right explains the lines.

**Do:** nothing. Optionally point the cursor at the FAILING badge on `checkout`.

**Say:**
> "Checkout is throwing 502s. Something changed, but the answer is spread across Terraform, Kubernetes and
> our deploy pipelines. Tremlo puts all of it into one Relate graph."

### 2. Root cause in the terminal (0:12–0:38) · Terminal

**Do:** run `tremlo why "checkout 502s"`.

**On screen:**
- `Resolved 'checkout 502s' → checkout`
- A table with **#1 chg-0412, "Tighten sg-payments ingress to 10.0.2.0/24"**, two hops away, score 1.67.
  The runner-up is **chg-0410**, an auth scale-up.
- The evidence line: `checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412`
- The Cypher panel underneath.

**Say:**
> "I ask in plain words. Tremlo walks everything checkout depends on, finds what changed in the last
> 24 hours and ranks it. The top suspect: chg-0412 tightened the payments firewall two hours earlier. And
> here's the proof, as a path: checkout depends on payments, and payments sits behind that firewall. Below
> it, the exact Cypher it ran."

### 3. The tremor, visually (0:38–1:02) · Browser

**Do:**

1. Click **Find the cause** in the red incident strip (or **Root cause: checkout** in the **Ask** tab;
   they run the same question). The button changes to "Showing the likely cause", and the glow starts at the change `chg-0412` and travels
   to `sg-payments`, then `payments`, then `checkout`. At the end, `chg-0412` turns solid orange, marked CULPRIT.
2. Then click **Tremor check: sg-payments**. The tremor spreads up from the firewall to `payments` (tagged
   PCI), then `checkout`, then `storefront`.

**Say:**
> "Same answer, as a picture: the tremor travels from the change to the failing service. And before
> shipping a change, you check the tremor the other way: if this firewall changes, payments, which handles
> card data, then checkout, then the storefront could be affected."

### 4. Compliance (1:02–1:20) · Terminal

**Do:** run `tremlo pci`.

**On screen:** "PCI scope: 8 nodes", grouped as the card database `payments-db`, the services that reach it
(`payments`, `checkout`, `storefront`) and the network it depends on (`sg-db`, the two private subnets,
`vpc-main`), each with its path.

**Say:**
> "Compliance asks: what's in PCI scope, and why? The card database, every service that reaches it, and the
> network it sits on, each with the path that pulled it in."

### 5. Ask in plain English (1:20–1:45) · Terminal

**Do:** run `tremlo ask "checkout is throwing 502s, what changed?"`.

**On screen:** `openai · gpt-6-luna`, then the tool calls as they happen (for example
`tool 1  find_node(…)`, then `tool 2  root_cause(node="checkout")`), then an answer naming **chg-0412**,
with the path.

**Say:**
> "Or just ask. The model can only call Tremlo's own graph queries. You see every call, and it has to cite
> the path. The same graph is also open, read-only, to any MCP agent."

*Only say "like Claude Desktop" if you've tested it (task O1 in TASKS.md).*

### 6. Outro (1:45–2:00) · Terminal, then the GitHub page

**Do:** run `ls -lh data/tremlo.rl`, which shows a file of about 76 KB. Then cut to
https://github.com/dexkode4/tremlo.

**Say:**
> "All of this is one Relate file in the repo. No server, no cloud account. Clone it, run make demo, and
> you have the answer. Tremlo: see the tremor before you ship."

## Notes

- **What not to claim**
  - Say "could be affected" for the tremor check, not "will break".
  - Root-cause scores are a ranking, not proof. The script says "top suspect".
  - The infrastructure is sample data with a planted incident, which the README says too.
- **Optional line, if you have time** (scene 6, before "Clone it"): "It also reads real Terraform state: I
  ran it on a live AWS deployment." True as of Dec 5 (README, *Tested on real Terraform state*). Only for
  Terraform: Kubernetes ingest still relies on Tremlo's own annotations, so don't say "real Kubernetes".
- **If you run long, cut these first:**
  - the second click in scene 3 (the tremor check)
  - then scene 4
- **Upload:** YouTube or Vimeo, as **Public** or **Unlisted** (the rules need it publicly viewable). Check
  the link plays in a private window. Then add the link to the README (task S9).
