# Skill boundaries for a secrets-to-SPIFFE migration

Pages were read on 2026-12-15. This is R8. It uses the [roadmap](roadmap.md) and R1 to R7 as given, and does not restate them. A claim tagged `[vendor]` rests on a project describing its own product. `[independent]` is anyone else. `[proposal]` is a design in this note. `[inference]` is a deduction from the sources named beside it.

This note is not an ADR. The lab's ADRs record decisions the code follows. Nothing here changes code, and the glossary is unchanged. The glossary has no term for a Claude Code skill. The word "skill" below means a `SKILL.md` a person invokes, which is how [issue #330](https://github.com/travism26/harness-lab/issues/330) uses it.

## Question

How should the move from static service-to-service secrets to SPIFFE identity be split into agent skills? The starting hypothesis is four skills (Discover, Plan, Migrate one stage, Retire), a shared evidence file that is not a skill, and issuer setup that is not a skill. What do the public accounts and the worked example say should be merged or split?

## Findings

### Short answer

Keep the four skills. Do not merge Discover with Plan, and do not merge Migrate with Retire. Do not split Migrate by mechanism yet. Migrate advances only a pair whose approved treatment is "replace with an SVID". The other treatments stay in the plan until a worked example shows their stages. Issuer install and the evidence file stay outside the skills. [proposal]

No open pull request in this repo, and no remote branch, is already that note. Open [Goal #324](https://github.com/travism26/harness-lab/issues/324) and [Spec #325](https://github.com/travism26/harness-lab/issues/325) specify one skill that detects and converts two local Go services, and [issue #332](https://github.com/travism26/harness-lab/issues/332) specifies one eval for that skill. Those issues stay as they are. This note does not build them. [inference]

### 1. Order of work, and where the worked example leaves the roadmap

The roadmap's order is inventory, design, platform, one pilot pair, waves, retire, operate. Every pair moves secret only, then `either`, then `both`, then `SVID only`, then disabled, then deleted. [proposal] in the [roadmap](roadmap.md).

[Pull request #2](https://github.com/travism26/microservice-examples/pull/2) [independent] is one public repository moving one caller, notifications, onto an Istio-issued SVID for one route on user. [Issue #1](https://github.com/travism26/microservice-examples/issues/1) [independent] is the discovery scope: an inventory and a rerunnable check, and no change to anything that runs. The pull request's own commit list, read on 2026-12-15, puts the work in this order:

1. [Inventory](https://github.com/travism26/microservice-examples/commit/8685825e29d3544b8eb0fced54211e797fc3009d). Docs and a check. The inventory at the pull request head still holds that discovery, plus later "Fixed" lines.
2. Repo-wide preparation before any SVID stage. One of those commits [gives each workload in `infra/k8s` its own ServiceAccount](https://github.com/travism26/microservice-examples/commit/6945fe3acd28bd0d3c6e0f6ebe89e4c8e984c034). The inventory says that without this, Istio would have given those pods one shared SPIFFE ID.
3. [Install notes for Istio 1.31.5](https://github.com/travism26/microservice-examples/commit/bd09c8b1b991a66be355fea204a5105dd513c771). The diff is seven lines in `README.md`.
4. [Accept the SVID or the API key](https://github.com/travism26/microservice-examples/commit/449bd6ff8da809a1ef7e6c0ec034036928933a9f). The new middleware accepts the request when the forwarded certificate URI is `spiffe://cluster.local/ns/default/sa/notifications`, and otherwise accepts it when the key matches. It logs which one it used.
5. [Refuse the key at the proxy](https://github.com/travism26/microservice-examples/commit/b0cefab205d7354e04487c4f45a1cc46d609a42a). An `AuthorizationPolicy` allows only `sa/notifications` on port 3001, and `PeerAuthentication` is `STRICT` on that port. The commit message says the rollback is deleting those two policies, and that applying an older manifest does not delete them.
6. [Delete the key](https://github.com/travism26/microservice-examples/commit/0f9b7648a22a39792ccdd1ed81b2c3295d0ca4f5) from the code, the manifests, and the docs. The inventory says a cluster that already created the Secret still has it until someone runs `kubectl delete secret`.

The pull request body gives the cluster results. On a throwaway k3s v1.32.13 cluster with Istio 1.31.5, the cells for port 3001 are:

| Caller | Before | The commit that accepts the SVID or the key | The commit that refuses the key | The commit that deletes the key |
|---|---|---|---|---|
| notifications | 200 by key | 200 by SVID | 200 by SVID | 200 by SVID |
| No identity, right key | 200 | 200 | refused | refused |
| Another identity, right key | 200 | 200 | 403 | 403 |

Deleting the two policies, to return from the refuse commit to the accept-either commit, took 0.2 seconds, measured three times. Restoring the deleted key took 33 seconds, measured once, with images already built. The author dates on the refuse commit and the delete commit are 2026-12-14T23:07:37Z and 2026-12-14T23:07:42Z. The pull request reports no unused period between those stages. [independent]

That sequence leaves the roadmap in four places. [inference]

- The accept-either commit is the roadmap's `either`. A caller with the right key and no identity still receives 200, so the secret alone still works. The inventory calls this stage `both`. The roadmap's `both` is the later stage, where the receiver requires the secret and an allowed SVID on the same call.
- The refuse commit is the roadmap's `SVID only`, enforced by the proxy, while the key is still in the manifests. The inventory calls it `disabled`. The roadmap's disabled stage switches the secret off where it was issued, after `SVID only` has already been quiet.
- The two bad callers are in the table at every column. They still succeed in the accept-either column. They fail in the refuse column, while the key still exists. The roadmap asks for that failure at `both`, so a missing secret cannot be what caused it.
- The install commit and the ServiceAccount commit are platform setup, once, before the pair stages. They are not a stage of the pair.

[Uber's post of 9 November 2023](https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/) [independent] was read in full from the [archive snapshot of 7 November 2026](https://web.archive.org/web/20261107152531id_/https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/). A direct request to the live URL returned 406. The post says SPIRE provides identity for 4,500 services on hundreds of thousands of hosts across four clouds, and that a Go and Java library subscribes for an SVID and injects tokens or TLS so service code stays free of that detail. Registration is built so one host does not hold every identity. The closing paragraph defers a secrets program and a service mesh to later posts. The post has no secret inventory, no per-pair stages, and no deletion. The work it describes is the platform, then a library that many services pick up, then ongoing operation. [independent]

[Macquarie's post of 6 November 2024](https://medium.com/macquarie-engineering-blog/embracing-modern-identity-with-spiffe-and-hashicorp-vault-a-macquarie-bank-journey-9f17ae748f82) [independent] was read from the [archive snapshot of 8 July 2026](https://web.archive.org/web/20260708170811id_/https://medium.com/macquarie-engineering-blog/embracing-modern-identity-with-spiffe-and-hashicorp-vault-a-macquarie-bank-journey-9f17ae748f82). A direct request to the live URL returned 403. The HTML text describes a move away from LDAP static system accounts. A pod logs into Vault with a JWT issued by Google Cloud. Vault creates an entity whose alias is a numeric cloud id. A later step, fed by an ITSM lookup, replaces that id with a SPIFFE ID that carries an application name and an environment. Vault's OIDC role then issues a JWT-SVID. The post says the `sub` claim cannot be changed, so the SPIFFE ID is placed in `azp`, and the example role sets `ttl` to 24 hours. The takeaways say SPIFFE IDs must be unique, trust domains must be taken seriously, cloud identifiers make poor SPIFFE IDs, and SPIFFE is authentication rather than authorization. Figures and two tables are images, so their cell text was not read. The prose has no inventory, no pilot pair, and no disable-then-delete sequence. The cloud JWT is the input and the SVID is the output, which is the reverse of exchanging an SVID for a cloud credential. [independent]

Square's ten-lessons PDF was not read. On 2026-12-15 the [PDF URL](https://static.sched.com/hosted_files/spiffespiredayna20/b7/Production%20Identity%20Day%202020%20Talk.pdf) returned 404, a WebFetch of the same URL returned 404, and the Internet Archive CDX API returned an empty list for it. The [sched event page](https://spiffespiredayna20.sched.com/event/fYnw/10-lessons-from-migrating-to-spiffe-after-10-years-of-service-identity-at-square) returned 403. The [YouTube page](https://www.youtube.com/watch?v=x642wq7lbpY) returned 200, and the saved HTML had no caption track. [confpad.io](https://confpad.io/conferences/production-identity-day-spiffe-spire-2020/10-lessons-from-migrating-to-spiffe-after-10-years-of-service-identity-at-square) returned 200, links that video, says the slides are none on file, and marks its summary "AI-written". This note does not use that summary. The [SPIFFE community presentations page](https://spiffe.io/docs/latest/spiffe-about/community-presentations/) [vendor] lists the talk, dated November 2020, and the one sentence under the title does not contain the lessons. R1 already records Square's order from the SPIFFE book. That order is not repeated here. The unread PDF does not move the split. [inference]

### 2. The four skills

The hypothesis holds, with three bounds. Discover stops at a draft verdict in R2's three words. Plan makes the binding treatment. Migrate runs only for "replace with an SVID", and only through `SVID only`. [proposal]

#### Discover

Inputs: the repository root, and R2's rule for which secrets an SVID can replace. [Issue #1](https://github.com/travism26/microservice-examples/issues/1) [independent] is the scope: list every secret and every unauthenticated link, and change nothing that runs.

Outputs, using the paths from that issue:

- `docs/spiffe-migration/inventory.md`. One row per secret: id, name, every definition site as `file:line`, consumers and how they receive it, purpose, what a copied value can reach, a draft verdict of replaceable, conditional, or stays, and how it was found.
- `docs/spiffe-migration/find-secret-refs.mjs` and the committed `docs/spiffe-migration/secret-refs.txt`. The script in the pull request prints names and locations, skips this folder and lockfiles, and has a `--check` mode that fails when the map and the inventory disagree.

Approval: a person accepts the inventory before Plan starts. The skill does not record that acceptance. Issue #1 says conversion is a follow-up after review. [independent]

A deterministic check can rerun the script, require byte-identical output, require `--check` to exit 0, and reject a line that contains a secret value. It cannot know that a caller is missing, or that `JWT_KEY` signs an end-user session. The inventory states that distinction, and a person has to. [inference]

#### Plan

Inputs: the accepted inventory.

Output: `docs/spiffe-migration/plan.md`.

- The issuer: Istio's built-in identity, SPIRE, or Vault issuing a JWT-SVID. When the issuer is Vault, the plan records the constraint from the Macquarie post: the SPIFFE ID goes in `azp` because `sub` is not configurable, and the example lifetime is 24 hours. [independent]
- The pair order.
- For each inventory id, one treatment: `replace-with-svid`, `exchange`, `broker`, `vault-fetch`, or `stays`. The worked example's API key is `replace-with-svid`. Its end-user signing key and its admin UI password are `stays`. [inference] from the inventory. `exchange` is an SVID handed to a cloud provider for a short-lived credential. `broker` is one gateway that holds a third-party key, such as an LLM API key, and that internal callers reach with an SVID. `vault-fetch` is a workload logging into a vault with its identity and receiving a secret back. None of those three has a stage list in the sources read for this note. [proposal]
- For each `replace-with-svid` pair, the stages in the roadmap's names, the rollback command for every stage except deleted, and a written reason if `both` is left out. The pull request left it out and called `either` by the name `both`. The plan file is where that exception is explicit. [proposal]
- The wait before disable and before delete, copied from the track in the roadmap. This note does not pick a new number.

Approval: a person approves the plan before the first Migrate run. That is the gate. [proposal]

A deterministic check can require every inventory id once, a treatment from the five words, roadmap stage names, a non-empty reason when `both` is absent, rollback text on every stage that has a way back, and no secret value. It cannot decide the issuer or the treatment. The Macquarie post's `sub` limit is a sentence a person confirms against the current Vault docs when the plan chooses Vault. [proposal]

#### Migrate one stage

Inputs: the approved plan, one pair id, and the stage to enter. The pair's treatment is `replace-with-svid`, and the stage is `either`, `both`, or `SVID only`.

Outputs: one commit, and one evidence file `docs/spiffe-migration/evidence/<pair>-<stage>.yml` in the format below. The skill stops. It does not open the next stage. It does not rewrite inventory rows. The pull request wrote "Fixed" back into the inventory on every commit, so the discovery text and the current state share one file. Separate files keep the snapshot stable. [proposal]

Approval: a person merges the commit. The plan's approval does not merge the commit. [proposal]

A deterministic check can require a one-commit diff, a stage that is the next one in the plan, paths limited to that pair plus the evidence file and the check map, a still-passing secret script, and unit tests that need no cluster. For a file whose stage is `both`, the evidence must show a refusal for a caller that presented the key and no allowed identity. The pull request's accept-either column would fail that check, which is the point of the fixed vocabulary. [proposal]

A person reads the cluster table and the measured rollback. The pull request says no unit test covers the access rule, because it lives in a manifest. Those rows stay a human record. A missing cluster run is not a pass. [inference]

#### Retire

Inputs: an evidence file whose stage is `SVID only`, and the waits written in the plan.

Outputs: two commits, in order. The first switches the secret off where it was issued and writes `docs/spiffe-migration/evidence/<pair>-disabled.yml`. The second, after a person has recorded that the wait elapsed, removes every copy from the repo and writes `docs/spiffe-migration/evidence/<pair>-deleted.yml`. The deleted file says whether a live cluster can still hold the object. The pull request's inventory has that sentence for `kubectl delete secret user-internal-api-key`. [proposal]

Approval: one approval for disable, and a second approval for delete. The skill refuses to delete when the disabled evidence file is missing or the plan's wait has no elapsed date written by a person. It does not decide that the wait is over. [proposal]

A deterministic check can require two commits, a delete file that names the disabled file, a secret script that no longer lists the id, and the plan's wait fields present. It cannot see the cluster. A person checks that nothing failed during the wait, and runs the hand delete of a Secret that git no longer contains. [proposal]

The pull request's git history does not contain that wait. Folding delete into Migrate would make that history the normal path. [inference]

#### What is not a skill

The evidence file is one format for every stage:

```yaml
pair: notifications->user
secret_id: S8
stage: SVID only
commit: b0cefab205d7354e04487c4f45a1cc46d609a42a
rollback:
  command: "kubectl delete authorizationpolicy/user peerauthentication/user"
  seconds: 0.2
  runs: 3
callers:
  - id: real
    presented: [svid]
    result: 200
  - id: no-identity
    presented: [key]
    result: refused
  - id: other-identity
    presented: [key, svid]
    result: 403
```

Those values are the refuse commit's row in the pull request table, under the roadmap's name `SVID only`. A check parses the file and allows only the roadmap's stage names. It rejects `both` when `no-identity` with `key` has result 200, which is the accept-either column. That column is `either`. [proposal]

Issuer install is one reviewed change, done once. The Istio commit is that change. Uber's post is that class of work at fleet scale. The ServiceAccount commit is part of the same setup: Migrate stops when the plan's pair still uses the default account, because the inventory says those pods would share one SPIFFE ID. [proposal]

### 3. How to evaluate the skills later

This is a proposal. It builds nothing. [proposal]

The fixture is a small fixed app of two or three services. One internal call uses a static token and is `replace-with-svid`. A second value behaves like a third-party API key, and a third signs an end-user session. The last two are `stays` or `broker`. They are not `replace-with-svid`. [proposal]

The lab glossary defines Average pass rate as the passed runs over the runs in one report, and Pass^3 as the cases that passed on every repeat, with three repeats. This proposal uses those two counts. It is not a Bench until the cases are recorded as Bench cases. [proposal]

Each case runs three times. The per-run checks need no cluster:

- Discover: the script matches the fixture map, the planted token is a row, a decoy string is a false positive, the signing key's draft verdict is stays, and the output contains no value.
- Plan: every id has one of the five treatments, stage names are the roadmap's, an omitted `both` has a reason, and the third-party key is not `replace-with-svid`.
- Migrate: the run produces one commit for the requested stage, and a result set that still accepts a bare key is not labeled `both`.
- Retire: a delete with no disabled evidence file fails.

Cluster checks are occasional and stay out of those counts: the caller table and a timed rollback, for Migrate and Retire. The pull request already separates unit tests from that cluster table. [proposal]

The first bar is an Average pass rate of about 80% on the per-run checks. Pass^3 is reported beside it. If each run passed independently with probability 0.8, about half the cases would pass all three repeats (0.8 cubed is 0.512). An 80% Average pass rate is then a weak Pass^3. The 80% figure is a bar to try, not a measured rate. [proposal] [inference]

[Issue #332](https://github.com/travism26/harness-lab/issues/332) grades one conversion skill, including a case with a second unrelated key. That set measures the bundled skill. It does not measure Discover, Plan, Migrate, and Retire apart. [inference]

### 4. What would change the split

- A second pair where skipping `both` hides a broken identity check. The plan template would then stop allowing that omission. The skills stay four. [proposal]
- Draft verdicts that match the approved treatment on every row, in two further repositories. Discover and Plan could then merge. The JWT row in this example is the kind of row that blocks that merge today. [proposal]
- A worked `exchange`, `broker`, or `vault-fetch` whose steps are not the six stages. Migrate would then split, one skill per treatment. The Macquarie post is an issuer design, so it is not that example. [proposal]
- A delete that breaks a caller the inventory missed. Retire's separate wait would stay, and the wait would take its number from that incident. The pull request's delete, with no reported wait and one caller on a test cluster, does not justify folding Retire into Migrate. [inference]
- A low Pass^3 on Migrate because the app-code stage and the manifest-only stage fail for different reasons. Migrate would then split by mechanism. One pull request is not that evidence. [proposal]
- The Square PDF, once its bytes are in hand, naming a step none of the four skills can hold. [proposal]
- The secrets-program post Uber's article says it intends to write. It is not this article. [independent]

## Aspiration vs evidence

**What the worked example shows.** One repository inventoried its secrets, prepared ServiceAccounts and a signing key, documented an Istio install, then moved one pair through accept-either, proxy refusal, and delete. Rollbacks were timed. The git history records no wait before delete. The stage names in the inventory do not match the roadmap's names for the same results. [independent]

**What the two posts show.** Uber runs the issuer fleet and a client library, and does not describe retiring secrets. Macquarie describes Vault issuing JWT-SVIDs from cloud logins and ITSM data, and does not describe a pair's stages. [independent]

**What this note proposes.** Four skills, one evidence format, Migrate limited to `replace-with-svid`, and an 80% Average pass rate as a first bar on checks that need no cluster. No skill has been written, and the bar has not been measured. [proposal]

## Sources

- [independent] https://github.com/travism26/microservice-examples/pull/2: description, 19 commits, and the diff, read 2026-12-15. The pair migration is the last four commits.
- [independent] https://github.com/travism26/microservice-examples/issues/1: discovery scope. Read: full
- [independent] https://github.com/travism26/microservice-examples/commit/8685825e29d3544b8eb0fced54211e797fc3009d: inventory commit. Read: message and the inventory at the pull request head
- [independent] https://github.com/travism26/microservice-examples/commit/6945fe3acd28bd0d3c6e0f6ebe89e4c8e984c034: ServiceAccount commit. Read: message. The inventory states the result
- [independent] https://github.com/travism26/microservice-examples/commit/bd09c8b1b991a66be355fea204a5105dd513c771: Istio install notes. Read: full patch
- [independent] https://github.com/travism26/microservice-examples/commit/449bd6ff8da809a1ef7e6c0ec034036928933a9f: accept SVID or key. Read: full patch
- [independent] https://github.com/travism26/microservice-examples/commit/b0cefab205d7354e04487c4f45a1cc46d609a42a: refuse the key at the proxy. Read: full patch
- [independent] https://github.com/travism26/microservice-examples/commit/0f9b7648a22a39792ccdd1ed81b2c3295d0ca4f5: delete the key. Read: the patch, excluding lockfile hunks
- [independent] https://github.com/travism26/microservice-examples/blob/0f9b7648a22a39792ccdd1ed81b2c3295d0ca4f5/docs/spiffe-migration/inventory.md: inventory at the pull request head. Read: full
- [independent] https://web.archive.org/web/20261107152531id_/https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/: Uber, 9 November 2023, full text from this snapshot. The live URL returned 406
- [independent] https://web.archive.org/web/20260708170811id_/https://medium.com/macquarie-engineering-blog/embracing-modern-identity-with-spiffe-and-hashicorp-vault-a-macquarie-bank-journey-9f17ae748f82: Macquarie, 6 November 2024, HTML text from this snapshot. Figures and two tables are images. The live URL returned 403
- [vendor] https://spiffe.io/docs/latest/spiffe-about/community-presentations/: lists the Square talk and one sentence under the title. Read: that entry
- [independent] https://confpad.io/conferences/production-identity-day-spiffe-spire-2020/10-lessons-from-migrating-to-spiffe-after-10-years-of-service-identity-at-square: video link, "slides: none on file", summary marked AI-written. The summary was not used
- [independent] https://www.youtube.com/watch?v=x642wq7lbpY: page returned 200. No caption track in the HTML. The video was not watched
- [independent] https://static.sched.com/hosted_files/spiffespiredayna20/b7/Production%20Identity%20Day%202020%20Talk.pdf: Square's ten lessons. Read: not reached (404)
- [independent] https://spiffespiredayna20.sched.com/event/fYnw/10-lessons-from-migrating-to-spiffe-after-10-years-of-service-identity-at-square: event page. Read: not reached (403)
- [independent] https://github.com/travism26/harness-lab/issues/324: open goal for one two-service demo. Read: full
- [independent] https://github.com/travism26/harness-lab/issues/325: open spec for that demo, one skill. Read: full
- [independent] https://github.com/travism26/harness-lab/issues/330: the single conversion skill. Read: full
- [independent] https://github.com/travism26/harness-lab/issues/332: eval set for that one skill. Read: full

## Unknowns

- **Square's lessons.** The PDF, the sched page, and a transcript were not in hand. A search index returned a partial extract of the PDF. It was not checked against the file, so it is not used. The confpad summary is marked AI-written and is not used. R1's reading of the SPIFFE book still stands for Square, and it was not re-opened for this note.
- **Macquarie's figures.** Figure 7 and tables 1 and 2 are images in the snapshot. The step-by-step cells were not read. The prose around them was.
- **Uber's secrets program.** The post names it as a future topic. There is no secret-retirement order in the post that was read.
- **The wait.** The worked example reports no unused period before delete. The roadmap's 7 days and 90 days are still proposals with no new measurement.
- **Cluster re-run.** The caller table and the rollback times are taken from the pull request. This note did not re-run the cluster.
- **The open demo.** Issues #324 to #332 still specify one skill and one eval. This note does not close them.
- **Glossary.** "Skill" is not a glossary term. This note does not add one.
