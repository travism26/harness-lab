# Roadmap: moving service-to-service authentication from static secrets to SPIFFE identity

## Question

What is the start-to-finish roadmap for moving an organization from static service-to-service secrets to SPIFFE workload identity, with one track for a large regulated organization, one for a small team, and a sourced case for why the move is faster and more secure?

This doc joins eight research notes. Each note holds the detail and the full source list:

- R1: [landscape and prior art](01-landscape-and-prior-art.md)
- R2: [discovery and inventory](02-discovery-and-inventory.md)
- R3: [enterprise phases and gates](03-enterprise-roadmap-phases-and-gates.md)
- R4: [compliance and evidence](04-compliance-and-evidence-mapping.md)
- R5: [fast-team playbook](05-fast-team-playbook.md)
- R6: [migration patterns](06-migration-patterns.md)
- R7: [before/after comparison design](07-before-after-comparison-design.md)
- R8: [skill boundaries](08-skill-boundaries.md)

Terms used here:

- An **SVID** is the short-lived X.509 certificate or JWT that carries a service's SPIFFE ID.
- A **service pair** is one caller and one receiver.
- A **gate** is a signed decision to start or finish a phase.
- `[vendor]` marks a project or company describing its own product. `[independent]` marks anyone else. `[proposal]` is this roadmap's design. `[inference]` is its deduction.

## Findings

### One-page summary

```mermaid
flowchart TB
  subgraph E["Track 1: large regulated organization"]
    direction LR
    E1["1 Sponsor"] --> E2["2 Inventory"] --> E3["3 Design"] --> E4["4 Platform"] --> E5["5 Pilot pair"] --> E6["6 Waves"] --> E7["7 Retire secrets"] --> E8["8 Operate"]
  end
  subgraph P["What happens to every service pair, in both tracks"]
    direction LR
    P0["secret only"] --> P1["either: secret or SVID"] --> P2["both: secret and SVID"] --> P3["SVID only"] --> P4["secret disabled"] --> P5["secret deleted"]
  end
  subgraph F["Track 2: small team"]
    direction LR
    F1["A Prepare"] --> F2["B Issuer"] --> F3["C Pilot pair"] --> F4["D Retire secret"] --> F5["E Next pairs"] --> F6["F Operate"]
  end
  E --> P
  F --> P
```

- **One core, two tracks.** Both tracks move a service pair through the same steps. They differ in how much must be known, approved and recorded first, and in how long they wait before deleting a secret. [proposal]
- **The security case is sound but unmeasured.** NIST recommends service certificates that live for hours, because a stolen one works only until it expires ([SP 800-204A, SM-DR13](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]). No source in R1 to R7 measured static secrets against SPIFFE. [inference]
- **The speed case is weak.** The public figures are forecasts or have no data behind them. Approve the move for security, and treat speed as something the pilot must prove. [proposal]
- **No named organization has published a complete move from static secrets to SPIFFE between its own services.** The steps below combine partial accounts with published advice. [inference]
- **Every gate number, waiting period and role assignment here is a proposal.** None comes from a measured program. [proposal]
- **There is no calendar.** The time to deploy SPIRE is unverified. [inference]

### Decisions that settle differences between the notes

| # | Where the notes differ | Decision |
|---|---|---|
| 1 | R5 keeps requiring the secret, adds optional mTLS, then requires both. R6 accepts either, then refuses the secret one caller at a time. | Accept `either` only while callers move. Then require `both` for a short time. Then `SVID only`. [proposal] |
| 2 | R5 waits one certificate lifetime and one redeploy, then revokes. R3 waits 90 days, then 30 days disabled. R6 disables it before the receiver requires SVIDs. | Always disable before deleting, as AWS advises for access keys even when they look unused ([AWS key update](https://docs.aws.amazon.com/IAM/latest/UserGuide/id-credentials-access-keys-update.html) [vendor]). Enterprise: 90 days unused including a quarter-end, then 30 days disabled. Small team: a shorter wait only if no quarter-end or batch job uses the secret. [proposal] |
| 3 | Both start with low-risk pairs. R3 pilots three to five, then ranks by client count. R2 pilots one, then ranks by risk score. | Move one low-risk pair first. Then take the highest risk tier first, and within a tier the receiver with the fewest clients. [proposal] |
| 4 | R3 uses the company PKI only under some conditions. R4 cites NIST, which roots the signing certificate in it. R5 defers it. | Enterprise: chain to the company PKI by default ([SP 800-204A, SM-DR12](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]). Small team: a self-signed root is allowed, as a recorded risk with an owner. [proposal] |
| 5 | The X.509-SVID default is 1 hour in the SPIRE server ([SPIRE 1.16.0 reference](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_server.md) [vendor]) and 4 hours in its Helm chart 0.31.1 ([chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml) [vendor]). | Use 1 hour for every SVID that SPIRE issues, in both tracks. With the Helm chart, set `defaultX509SvidTTL: 1h` explicitly. Istio's built-in identity keeps its 24 hour default as a recorded exception, until open question 4 is answered. [proposal] |
| 6 | R1, R3 and R5 repeat vendor estimates of SPIRE deployment time. | Give no calendar. The estimates show no data. [proposal] |
| 7 | R3 has eight phases. R4 has six evidence phases. | Use R3's eight. The evidence column of Track 1 shows where each R4 phase lands. [proposal] |
| 8 | R3 lets a wave pass with 99% of calls on SVIDs. | Require zero calls that carry only the secret. `both` would break the remaining 1%. [inference] |

Why 1 hour, and what it costs:

- Agents renew at about half the lifetime ([SPIRE rotation code](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/common/rotationutil/rotationutil.go) [vendor]). A dead issuer must therefore be repaired in roughly 30 minutes at 1 hour, or 2 hours at 4 hours. [inference]
- A copied SVID works for at most 1 hour instead of 4. The R7 lab also uses 1 hour, so its results will be comparable. [inference]
- A team that cannot repair the issuer in 30 minutes should add a second SPIRE server, not raise the lifetime unnoticed. [proposal]

### How one service pair moves

Both tracks use this table. [R6](06-migration-patterns.md) covers the mechanisms. [proposal]

| Stage | What the receiver accepts | Move on when | Way back |
|---|---|---|---|
| 1. `either` | The secret or an SVID, for example through a new port. The SPIFFE book recommends a new port because it eases rollback ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). | Every call from every caller presents an SVID. [proposal] | Turn the caller's flag off. [proposal] |
| 2. `both` | Only calls with the secret and an allowed SVID. A stolen secret alone now fails. [inference] | The real caller succeeds. Both bad callers below are refused. Rollback has been timed. [proposal] | Return to `either`. [proposal] |
| 3. `SVID only` | Only an allowed SVID. The secret is no longer sent or checked, but still exists. Log every attempt to use it. [proposal] | The unused period ends with no attempt. [proposal] | Return to `either`, and have callers send the secret again. Keep it deployed until stage 5. [proposal] |
| 4. Disabled | As above. The secret is switched off where it was issued. The known callers no longer use it, so this step finds users and receivers missing from the list. [proposal] | The disabled period ends with no failure anywhere. [proposal] | Switch the secret on again, then return to `either`. [proposal] |
| 5. Deleted | As above. Every copy is removed. [proposal] | The old value is refused everywhere it used to work. [proposal] | None. Issue a new secret as an emergency change. [proposal] |

Five rules make the stages safe:

- **Callers keep sending the secret until stage 3.** A caller that drops it during `either` breaks when the receiver moves to `both`. [inference]
- **Give each caller its own secret before stage 1** when a receiver has many callers. Shared secrets hide the source of a compromise ([OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent]), and they also hide which caller has not moved. [inference]
- **Count the unused period per secret, not per receiver.** If one secret opens three receivers, the clock starts when the last one reaches `SVID only`. [proposal]
- **Never fall back silently.** A failed SVID check must not retry with the secret alone. [proposal]
- **During stages 1 and 2, test with two bad callers that hold the valid secret:** one with no identity, and one with a valid identity that is not allowed. Without the secret, a missing secret could cause the refusal and hide a broken identity check. [proposal]

In a mesh, the application keeps checking the secret while Istio's `PERMISSIVE` mode accepts plaintext and mutual TLS ([Istio mTLS migration](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor]). The pair then goes from the secret alone to `both`, and never accepts an SVID alone during the overlap. [inference]

### Track 1: large regulated organization

The entry gate of each phase is the signed exit gate of the phase before it, plus the inputs listed. Phases 6 to 8 overlap, one wave at a time. The phase order and the numbers come from [R3](03-enterprise-roadmap-phases-and-gates.md), changed by the decisions above. [proposal]

| Phase | Entry gate | Main work | Exit gate |
|---|---|---|---|
| 1. Sponsorship | A problem statement citing incidents or audit findings, and a candidate sponsor. [proposal] | Name who runs the servers, deploys agents and writes registration entries ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Add on-call duty. [proposal] | Charter signed. Every business unit in scope has a named lead. 12 months of platform staff funded. [proposal] |
| 2. Inventory | Read access to vaults, repositories, clusters and authentication logs. [proposal] | List what each receiver accepts, then find its callers. Score the risk with [R2](02-discovery-and-inventory.md)'s table. Record today's onboarding time, rotation time and oldest credential as the baseline. [proposal] | All top-tier credentials, and 95% of the rest, have an owner and known callers. A second scan finds under 5% new items. [proposal] |
| 3. Design | PKI policy, availability targets and the list of runtimes. [proposal] | Choose trust domain, ID format, CA chain, lifetimes and authorization rules. Changing IDs later means changing every rule that names them ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]). | The ID format works on paper for 10 real services covering every runtime. Every high-severity threat has an owner and a date. [proposal] |
| 4. Platform | Approved change record and a separate test environment. [proposal] | Run more than one server, because one is a single point of failure ([SPIRE scaling](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]). Turn on audit logging, which is off by default ([SPIRE 1.16.0 reference](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_server.md) [vendor]). | Failure tests passed, including loss of servers, database and upstream CA. 30 days at 99.9% successful issuance in test. One timed restore, and one rehearsed upgrade and downgrade. [proposal] |
| 5. Pilot | One low-risk pair that can use SVIDs now, with named owners. [proposal] NIST says a first move may start with a low-risk process ([SP 800-207](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]). | Take the pair through `either`, `both` and `SVID only`. Run both bad-caller tests and two rollbacks. [proposal] | 30 production days including a month-end, with no major incident. Both rollbacks under 15 minutes. Both bad callers refused. [proposal] |
| 6. Waves | Named owners, on-call staff who have done a rollback drill, and a baseline error rate for each wave. [proposal] | Highest risk tier first, fewest clients first within it. Put a pair that needs a proxy or gateway in the first wave. [proposal] Expect over 6 months of overlap where many teams are clients ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). | Per wave: zero secret-only calls for 14 days, error rate within 0.1 percentage points of baseline, every receiver on `both`. For the phase: every service moved, or a dated exception. [proposal] |
| 7. Retire secrets | The receiver is on `both`, and the secret has usage logs. [proposal] | Move to `SVID only`, wait, disable, wait, delete. Look for quarter-end and other rare jobs first ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). | Per secret: 90 days unused including a quarter-end, then 30 days disabled without an incident, then deleted. For the phase: no active secret in scope without an exception. [proposal] |
| 8. Operate | First wave through Phase 7, and a staffed on-call rota. [proposal] | Upgrade servers before agents, one minor version at a time ([SPIRE upgrade guide](https://raw.githubusercontent.com/spiffe/spire/main/doc/upgrading.md) [vendor]). Block new static secrets. [proposal] | Every quarter: no expired exception, no unapproved new secret, one failure test passed. [proposal] |

In the owner column, the first name does the work and the second approves the exit gate. The platform team never approves its own gate, in line with separation of duties ([SP 800-53, AC-5](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf) [independent]). The full RACI is in [R3](03-enterprise-roadmap-phases-and-gates.md) and is a proposal.

| Phase | Does, approves | Evidence to keep, with the matching R4 phase | Rollback or stop | Metric |
|---|---|---|---|---|
| 1. Sponsorship [proposal] | Platform and security, sponsor | No R4 phase. Charter, roles and exception policy. | Stop if no executive or no on-call team accepts the work. | Business units with a lead |
| 2. Inventory [proposal] | Service owners, security | R4 phase 1. Secret list without values, and call map. NIST's inventory rule for keys also excludes the key values ([SP 800-57, 9.2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf#page=130) [independent]). | Do not schedule a service with unknown callers. | Credentials with an owner and known callers |
| 3. Design [proposal] | Platform, security with PKI | R4 phase 2. Risk analysis, CA design, lifetime choice with its reason, and list of logged events. | Go back if a runtime has no attestation method and no gateway plan. | High-severity threats without an owner |
| 4. Platform [proposal] | Platform, change board | No R4 phase. Failure test results, restore time and a sample audit record. | Downgrade agents first, then servers ([SPIRE upgrade guide](https://raw.githubusercontent.com/spiffe/spire/main/doc/upgrading.md) [vendor]). | Issuance success and restore time |
| 5. Pilot [proposal] | Platform and service owners, sponsor | R4 phase 3. Approved registration entries, attestation settings and refused-caller tests. NIST asks for authentication before issuance ([SP 800-204A, SM-DR16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]). | Return to `either`. Pause if a rollback fails. | Time to roll back |
| 6. Waves [proposal] | Platform and service owners, change board | R4 phase 4. Method used by each call, open exceptions with end dates, and rollback test. | Return one service to `either`. Freeze later waves after two rollbacks in a row. | Secret-only calls and overdue exceptions |
| 7. Retire secrets [proposal] | Service owners, security | R4 phase 5. Old secret refused in a test, deletion from every store, approval and date. | Switch the secret on again during the 30 days. | Active static secrets by risk tier, and age of the oldest |
| 8. Operate [proposal] | Platform and service owners, sponsor | R4 phase 6. Entry review, CA rotation record and log retention setting. | Halt onboarding if the service level is missed two months in a row. | New static secrets and remaining CA lifetime |

**What the inventory must decide.** SPIFFE replaces a secret only when the secret proves who is calling and the receiver can check an SVID, directly or through an exchange. [inference] API keys between your own services qualify. Some database passwords do not yet. PostgreSQL compares the certificate's Common Name with the user name ([PostgreSQL](https://www.postgresql.org/docs/current/auth-cert.html) [vendor]), while an SVID carries its ID in a URI SAN ([X509-SVID standard](https://github.com/spiffe/spiffe/blob/main/standards/X509-SVID.md) [vendor]). Secrets that stay go on the exception list. [proposal]

**What scanners miss.** On a labeled 2023 benchmark, Gitleaks found 88% of secrets and TruffleHog 52% ([NC State comparison](https://arxiv.org/html/2307.00714v1) [independent]). Custom internal keys have no known format, so start from each receiver's authentication code and logs. [proposal]

**Change board.** After the pilot, ask for standing approval to add an SVID endpoint. NIST allows pre-approved change types ([SP 800-128](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-128.pdf) [independent]). Keep full review for `SVID only`, secret deletion, CA changes and federation. [proposal]

### Vaults, PKI and federation in Track 1

- **Keep the vault** for secrets that SPIFFE cannot replace. Let services log in to it with an SVID, which removes the stored login credential. Vault still returns a token with its own lifetime ([SPIRE and Vault](https://spiffe.io/docs/latest/keyless/vault/readme/) [vendor]).
- **Check the Vault edition.** The `spiffe` login method needs an Enterprise license ([Vault SPIFFE auth](https://developer.hashicorp.com/vault/docs/auth/spiffe) [vendor]). The SPIFFE project shows a `jwt` login that binds a role to one SPIFFE ID ([SPIRE and Vault](https://spiffe.io/docs/latest/keyless/vault/readme/) [vendor]). With the `cert` login, set `allowed_uri_sans`, which defaults to allowing every URI ([Vault cert API](https://developer.hashicorp.com/vault/api-docs/auth/cert) [vendor]).
- **Turn on Vault auditing.** It is off on a new cluster ([Vault audit](https://developer.hashicorp.com/vault/docs/audit) [vendor]). Run the new login beside the old one and move one workload at a time. [proposal]
- **The company PKI must sign automatically.** SPIRE's CA lives 24 hours by default ([SPIRE 1.16.0 reference](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_server.md) [vendor]), so a manual signing ceremony does not fit. [inference] The Vault PKI plugin does not suit nested SPIRE with JWT-SVIDs ([plugin docs](https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_server_upstreamauthority_vault.md) [vendor]).
- **Check the SPIFFE ID, not only the chain.** With a shared root, a receiver that checks only the chain also trusts other certificates from that root. [inference]
- **Test a cold start.** If Vault signs SPIRE's CA and also accepts SVIDs, each needs the other to start. Prove the order in Phase 4. [proposal]
- **Defer federation** until after the pilot. Several clusters alone do not need it, because nested SPIRE can keep them in one trust domain ([SPIRE scaling](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]). Federation is one-way, so mutual authentication needs two relationships ([SPIFFE Federation](https://spiffe.io/docs/latest/spiffe-specs/spiffe_federation/) [vendor]). Both security teams sign its gate. [proposal]

### Track 2: small team

This track assumes one team, one Kubernetes cluster and a few services. [proposal] [R5](05-fast-team-playbook.md) has the settings to change and the commands behind each check.

**Choose the issuer first.** [proposal]

- **Istio's built-in identity** fits when both services run in one cluster. It needs no application change ([Istio security](https://istio.io/latest/docs/concepts/security/#authentication) [vendor]). Its certificates last 24 hours by default ([pilot-discovery reference](https://istio.io/latest/docs/reference/commands/pilot-discovery/) [vendor]), so the 1 hour decision does not apply until you change that. [inference]
- **SPIRE** fits when workloads run outside the cluster, the application needs the SVID itself, or you need to attest the node as well. [proposal]
- **Prefer Istio ambient mode to sidecars if latency matters.** [proposal] One study measured 99th percentile latency up 8% with Istio ambient and 166% with Istio sidecars at 3,200 requests a second. The baseline was the same service with no mesh and a 200 ms delay in each response ([mTLS service mesh report](https://arxiv.org/html/2411.02267v1) [independent]). Ambient is stable for a single cluster only ([Istio data plane modes](https://istio.io/latest/docs/overview/dataplane-modes/) [vendor]).

| Step (Track 1 phases) | Entry gate | Main work | Exit gate |
|---|---|---|---|
| A. Prepare (1 to 3) | One engineer owns the move, and the team controls both services. [proposal] | Pick one low-risk pair. Give each service its own service account. List every copy and caller of the secret. Write the rollback command. Record the root CA and lifetime decisions. [proposal] | Receiver logs show no caller missing from the list. Neither pod uses the `default` account. [proposal] |
| B. Issuer (4) | Step A done, and a cluster to test on. [proposal] | Install Istio, or SPIRE from its Helm chart's production instructions. The plain install is for "non production environments" ([Helm installation](https://spiffe.io/docs/latest/spire-helm-charts-hardened-about/installation/) [vendor]). Turn on kubelet verification, which the agent chart sets to `skip` ([agent chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/main/charts/spire/charts/spire-agent/values.yaml) [vendor]). | Each pod gets only its own ID. With SPIRE, an unregistered pod gets none. [proposal] |
| C. Pilot pair (5) | Both services can get an identity. [proposal] | `either`, then `both`, then the two bad-caller tests, then a practice rollback, then `SVID only`. [proposal] | The real caller succeeds without the secret. Both bad callers are refused. The rollback time is written down. [proposal] |
| D. Retire the secret (7) | The pair is on `SVID only`. [proposal] | If a quarter-end or batch job uses the secret, use Track 1's 90 and 30 days. Otherwise wait until the secret has been unused for 7 days and through one redeploy of each service. Disable it for 7 days. Delete every copy. [proposal] | The old value is refused everywhere it used to work. [proposal] |
| E. Next pairs (6) | The first secret is disabled with no failure. [proposal] | Rank the rest by risk, then by client count. Repeat C and D. [proposal] | No caller uses plaintext or a secret alone. Strict mode and default deny cover the namespace. [proposal] |
| F. Operate (8) | The first secret is deleted. [proposal] | Run the bad-caller tests and a secret scan in CI. Keep the issuer on a supported version. SPIRE fixes security bugs only in the current and previous minor series ([SPIRE security policy](https://raw.githubusercontent.com/spiffe/spire/main/SECURITY.md) [vendor]). | Every quarter: tests pass, no new static secret, and the deferred items below reviewed. [proposal] |

| Step | Does, approves | Evidence to keep | Rollback or stop | Metric |
|---|---|---|---|---|
| A. Prepare [proposal] | Lead engineer, a second engineer by pull request | Caller list, rollback command and risk note | Stop if a caller is unknown. | Callers found, against callers in the logs |
| B. Issuer [proposal] | Lead engineer, second engineer | Manifests in Git and the identity test output | Remove the issuer. Nothing depends on it yet. | Pods with exactly their own ID |
| C. Pilot pair [proposal] | Lead engineer, second engineer | Output of the good and bad caller tests | Return to `either`. | Time to roll back |
| D. Retire the secret [proposal] | Lead engineer, second engineer | Log query showing no use, and the refused-secret test | Switch the secret on again until it is deleted. | Days since last use |
| E. Next pairs [proposal] | Each service's engineer, lead engineer | One merged pull request per pair | Return that pair to `either`. | Static secrets left |
| F. Operate [proposal] | On-call engineer, lead engineer | CI history | Pause new pairs if the issuer fails twice in a month. | New static secrets and issuer downtime |

**Do not skip, in either track:**

- **Attestation.** Without it, any process that reaches the issuer can take an identity. [inference]
- **Authorization.** With mTLS alone, "anyone with a valid certificate can still access a service" ([Istio best practices](https://istio.io/latest/docs/ops/best-practices/security/) [vendor]).
- **A tested rollback, and the final deletion.** Until the secret is refused, a stolen copy still works. [inference]
- **Control over who can create pods.** That right lets a user run as any service account in the namespace ([Kubernetes RBAC](https://kubernetes.io/docs/concepts/security/rbac-good-practices/#workload-creation) [vendor]), and so take its identity. [inference]

**Defer in Track 2, until the trigger appears.** The triggers come from [R5](05-fast-team-playbook.md). [proposal]

- **More than one SPIRE server:** when you cannot promise a repair within about 30 minutes. [proposal]
- **A root from the company PKI:** when you add a second cluster, handle regulated data or already run a PKI. [proposal]
- **Federation and nested SPIRE:** when a second trust domain must call you, or you add a second cloud. [proposal]
- **Rules per route:** when a caller should reach some routes and not others. [proposal]
- **Change board, audit pack and full inventory:** when a second team edits policy, or an auditor or customer asks. [proposal]

### The two tracks side by side

| Topic | Large regulated organization | Small team | Why they differ |
|---|---|---|---|
| Governance | Sponsor, charter, change board | Lead engineer and pull request review | One team can see all its own changes. [proposal] |
| Inventory | Every credential in scope, scored | Every copy and caller of one secret at a time | An organization cannot rank what it has not listed. [inference] |
| Issuer | SPIRE, several servers | Istio built in, or SPIRE with one server | Many runtimes against one cluster. [proposal] |
| Root CA | Chained to the company PKI | Self-signed root as a recorded risk | NIST advises against self-signed mesh roots ([SP 800-204A, SM-DR12](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]). A small team may have no PKI to chain to. [inference] |
| X.509-SVID lifetime | 1 hour | 1 hour with SPIRE, 24 hour default with Istio | The issuer sets the default, not the size of the team. [inference] |
| First move | One low-risk pair | One low-risk pair | Same. Learn where a mistake is cheap. [proposal] |
| Order after that | Waves by risk tier, then client count | Pair by pair, same ranking | Waves let a change board review groups. [proposal] |
| Overlap | `either`, `both`, `SVID only` | Same, usually with one caller | A receiver with many client teams waits for the slowest one. [inference] |
| Wait before deletion | 90 days unused including a quarter-end, then 30 disabled | At least 7 unused, then 7 disabled, if no rare job uses the secret | Rare jobs are hard to list across many teams. [proposal] |
| Evidence | Signed record per phase, mapped to controls | Git history and test output | An auditor must be able to rely on it. [proposal] |
| Vault login and federation | Planned in Phase 3, built when needed | Deferred until a second trust domain or a remaining secret needs it | Each adds a dependency that must itself be available. [proposal] |
| Switch to the other track | Not applicable | When an auditor asks, regulated data arrives, or a second team edits policy | Those are the needs Track 1 is built for. [proposal] |

### The case for the move

Each claim names its baseline and a status. `Evidenced` means an independent source reports it. `Vendor-claimed` means only a project or a seller says so. `Testable` means the R7 lab design can measure it, but nobody has built the lab. Row numbers refer to R7's [measurement table](07-before-after-comparison-design.md#measurement-table). [proposal]

The problem is real. Cloudflare was breached in 2023 through one service token and three accounts that it had not rotated because "mistakenly it was believed they were unused" ([Cloudflare report](https://blog.cloudflare.com/thanksgiving-2023-security-incident/) [independent]). Half of Indeed's AWS IAM keys could reach some restricted data ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]). Both are self-reported, and neither shows that SPIFFE fixed it. [inference]

**More secure:**

| Claim | Baseline | Status | What supports it |
|---|---|---|---|
| A copied credential stops working sooner, even if nobody notices the theft | A static key that works until someone rotates it | Recommended by NIST, not measured. Testable, rows 5 and 6 | NIST gives the reason, not a result ([SP 800-204A, SM-DR13](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]) |
| There are fewer static secrets to protect | R7's well-run static setup: four API keys and two TLS keys | Testable, rows 1 and 2 | Expected count is zero application secrets. SPIRE's own signing keys remain ([chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml) [vendor]), and they matter more. [inference] |
| Logs name the calling service | One key shared by several callers | Testable, row 7 | Shared secrets hide the source of a leak ([OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent]). With one key per caller, expect little gain. [inference] |
| The design is closer to published control text | A bare API key as the only check | Evidenced for the wording, not for an audit result | NIST says not to protect sensitive APIs with API keys alone ([SP 800-204, MS-SS-1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204.pdf#page=26) [independent]) and asks for short-lived service credentials ([SP 800-207A, ID-SEG-REC-2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf#page=16) [independent]) |
| Credential incidents fall | One unnamed company before its rollout, 3.2 a month | Cannot be checked. Not testable in a lab | One author reports 0.4 a month after. Other policy changes shipped with it ([HackerNoon account](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent]) |

**Faster or cheaper:**

| Claim | Baseline | Status | What supports it |
|---|---|---|---|
| Rotation needs no restart | A secret in an environment variable, which the container does not see until it restarts ([Kubernetes](https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/#define-container-environment-variables-using-secret-data) [vendor]) | Vendor-claimed behavior. Testable, row 4 | Against a mounted file that the application reloads, expect a tie on restarts. [inference] |
| Connecting a service takes fewer manual steps | Square's earlier process: create AWS keys by hand and upload them | Evidenced, self-reported, no time given. Testable, row 3 | Square now needs a small config change. This covers calls to AWS, not calls between services ([Square](https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/) [independent]) |
| Provisioning falls from three months to under two weeks | Anthem's earlier process | Vendor-claimed, a 2020 forecast. A lab can count steps, not months | The forecast covers SPIFFE and other technologies together ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]) |
| Developers save 530 hours a year | 3 hours per new component, for 200 components | Vendor-claimed, a projection. Log real hours to test it | The book's own inputs multiplied, with no source beside them ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]) |
| Audits take less work | Reviewing each platform's method separately | Vendor-claimed, no number. Time one evidence request before and after | Uber and ByteDance staff say so in the project's book ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]) |
| Running costs fall | Kubernetes Secrets, as far as the source says | Vendor-claimed, no number. A small lab cannot settle it | Red Hat reports less operational burden in customer pilots ([Red Hat](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor]) |

**Where static secrets should win or tie.** A fair case includes these:

- **The move itself costs speed.** The HackerNoon author planned six months, took nine, and saw deploys fall 34%, with a weak baseline ([HackerNoon account](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent]). This cannot be checked either.
- **Outages.** Calls start to fail when SVIDs expire during an issuer outage. A static key keeps working. R7 row 10 tests this. [inference]
- **Deliberate revocation.** Removing a caller from the receiver's list should take the same time in both. Deleting only the registration entry should leave the SVID valid until it expires, according to [R7](07-before-after-comparison-design.md)'s reading of SPIRE's code. SPIRE's forced-rotation proposal left revoking a single SVID out of scope ([SPIRE issue 1934](https://github.com/spiffe/spire/issues/1934) [vendor]). R7 row 5 tests this. [inference]
- **Open connections.** mTLS checks identity when a connection starts and "is not performed again in subsequent calls" ([SP 800-207A](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf) [independent]). Limit how long a connection may live. [proposal]
- **Added load.** mTLS without a mesh raised 99th percentile latency by up to 3%, and client CPU and memory by up to 100%, in the study cited above ([mTLS service mesh report](https://arxiv.org/html/2411.02267v1) [independent]). R7 rows 8 and 9 test SPIRE itself. [proposal]

## Aspiration vs evidence

**What sources show happened.** The evidence is thin, and almost all of it is self-reported. [inference]

- Square ran SPIRE beside its old identity system and switched services with feature flags. It was still early in the move in 2020 ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). The old system already used mTLS, not static secrets ([Square, Lambda identities](https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/) [independent]).
- Square also replaced static AWS keys that had sometimes not changed for years. That is the clearest static-secret case from a named company, and it covers calls to a cloud provider ([Square, AWS OIDC](https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/) [independent]).
- Indeed ran SPIRE in production for over a year across 3,000 pods. It turned mesh mTLS off for a time while it changed a socket name ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- Uber's library rollout stalled at about 10% adoption, and proxies replaced it. This is a secondhand recap ([KubeCon recap](https://blog.gitguardian.com/kubecon-2025) [independent]).
- One small team had a mesh on a production service within days. It used Linkerd for load balancing, not SPIFFE to replace secrets ([Salt Security post](https://www.cncf.io/blog/2021/12/13/improving-platform-efficiency-reliability-and-performance-in-one-week-with-linkerd/) [independent]).
- Measured by researchers: the scanner recall and mesh latency figures above ([NC State comparison](https://arxiv.org/html/2307.00714v1) [independent], [mTLS service mesh report](https://arxiv.org/html/2411.02267v1) [independent]).

**What sources recommend, predict or market:**

- The phase order follows NIST's advice: inventory, then policy, then a first deployment, then expansion. NIST gives no outcome data for it in the parts read ([SP 800-207, 7.3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]).
- Defakto puts small SPIRE deployments at 6 to 12 months and complex ones at 12 to 24. It sells an alternative and shows no data, so this is `unverified` ([Defakto blog](https://www.defakto.security/blog/simplifying-spiffe-accessible-workload-identity-with-spirl/) [vendor]).
- The 6 month overlap, the new port and the warning about quarter-end jobs are advice in the project's book, not results ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- The stages, gates, waits, roles and ranking in this roadmap are design. Nobody has run them as written. [proposal]

## Sources

Only sources cited above are listed. The eight notes list the rest.

- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf: root CA, certificate lifetime, authentication before issuance (May 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204.pdf: no API keys alone for sensitive APIs (August 2019). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf: migration steps, low-risk start (August 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf: short-lived service identity, connection-level checks (September 2023). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf: separation of duties, AC-5 (September 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf: inventories without key values (May 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-128.pdf: pre-approved change types (August 2011). Read: part
- [independent] https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html: shared secrets hide the source of a leak. Read: part
- [independent] https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/: adopter account, key counts, ID format (July 2024). Read: part
- [independent] https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/: static AWS keys replaced (August 2021). Read: part
- [independent] https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/: existing mTLS before SPIRE (August 2020). Read: part
- [independent] https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent: one author's before and after numbers, company not identified in the account (March 2026). Read: part
- [independent] https://blog.cloudflare.com/thanksgiving-2023-security-incident/: breach through unrotated credentials. Read: part
- [independent] https://blog.gitguardian.com/kubecon-2025: secondhand recap of Uber's rollout (November 2025). Read: part
- [independent] https://www.cncf.io/blog/2021/12/13/improving-platform-efficiency-reliability-and-performance-in-one-week-with-linkerd/: small-team mesh account. Read: part
- [independent] https://arxiv.org/html/2307.00714v1: nine secret scanners compared (2023). Read: part
- [independent] https://arxiv.org/html/2411.02267v1: mTLS and mesh overhead (2024), one author at Red Hat. Read: part
- [vendor] https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf: rollout advice, adopter chapters, projections (2020). Read: part
- [vendor] https://spiffe.io/docs/latest/planning/scaling_spire/: single server risk, nested SPIRE. Read: part
- [vendor] https://spiffe.io/docs/latest/spiffe-specs/spiffe_federation/: one-way federation. Read: part
- [vendor] https://spiffe.io/docs/latest/keyless/vault/readme/: JWT-SVID login to Vault. Read: part
- [vendor] https://spiffe.io/docs/latest/spire-helm-charts-hardened-about/installation/: Helm install types. Read: part
- [vendor] https://github.com/spiffe/spiffe/blob/main/standards/X509-SVID.md: SPIFFE ID in the URI SAN. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_server.md: server defaults. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/common/rotationutil/rotationutil.go: renewal at half the lifetime. Read: full
- [vendor] https://github.com/spiffe/spire/issues/1934: single SVID revocation out of scope. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/upgrading.md: upgrade and downgrade order. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_server_upstreamauthority_vault.md: Vault plugin limit. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/SECURITY.md: supported versions. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml: chart 0.31.1 sets 4 hours. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/helm-charts-hardened/main/charts/spire/charts/spire-agent/values.yaml: kubelet verification set to `skip`. Read: part
- [vendor] https://istio.io/latest/docs/concepts/security/: no application change. Read: part
- [vendor] https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/: permissive and strict modes. Read: part
- [vendor] https://istio.io/latest/docs/reference/commands/pilot-discovery/: 24 hour default. Read: part
- [vendor] https://istio.io/latest/docs/overview/dataplane-modes/: ambient mode status. Read: part
- [vendor] https://istio.io/latest/docs/ops/best-practices/security/: mTLS is not authorization. Read: part
- [vendor] https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/: environment variables and restarts. Read: part
- [vendor] https://kubernetes.io/docs/concepts/security/rbac-good-practices/: pod creation rights. Read: part
- [vendor] https://docs.aws.amazon.com/IAM/latest/UserGuide/id-credentials-access-keys-update.html: deactivate before deleting. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/auth/spiffe: Enterprise license. Read: part
- [vendor] https://developer.hashicorp.com/vault/api-docs/auth/cert: `allowed_uri_sans` default. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/audit: auditing off by default. Read: part
- [vendor] https://www.postgresql.org/docs/current/auth-cert.html: Common Name check. Read: part
- [vendor] https://www.redhat.com/en/blog/passwordless-workload-identity-openshift: pilot claims (August 2026). Read: part
- [vendor] https://www.defakto.security/blog/simplifying-spiffe-accessible-workload-identity-with-spirl/: deployment time claim (November 2023). Read: part
- [independent] https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/: Uber's main write-up. Read later in [R8](08-skill-boundaries.md), from an archive snapshot. Direct request returned 406
- [independent] https://medium.com/macquarie-engineering-blog/embracing-modern-identity-with-spiffe-and-hashicorp-vault-a-macquarie-bank-journey-9f17ae748f82: bank case with Vault. Read later in [R8](08-skill-boundaries.md), from an archive snapshot. Direct request returned 403
- [independent] https://static.sched.com/hosted_files/spiffespiredayna20/b7/Production%20Identity%20Day%202020%20Talk.pdf: Square's ten lessons. Read: not reached (404 on 2026-12-15; see [R8](08-skill-boundaries.md))
- [independent] https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312: official HIPAA safeguards text. Read: not reached
- [independent] https://www.aicpa-cima.com/resources/article/2017-trust-services-criteria-with-revised-points-of-focus-2022: official SOC 2 criteria. Read: not reached

## Unknowns

### What public sources could not establish

- **A complete migration.** No named organization has published one from static secrets to SPIFFE between its own services. Nobody reports how long both methods ran, how many secrets were deleted, or a rollback that was used.
- **Regulated evidence.** No public account was found of a hospital, insurer or bank finishing this move with its change records or audit results. No source shows an auditor accepting SPIRE records.
- **Time and cost.** The time to deploy SPIRE, to take an inventory, or to move a small team's first pair is unknown.
- **The HackerNoon numbers.** Nine months, incidents from 3.2 to 0.4 a month and 34% fewer deploys come from one author who does not say which company the account describes. They cannot be checked.
- **The gate numbers and waits.** They have no published basis. Change them after the pilot.
- **Istio at 1 hour.** Its 24 hour default is documented. How to shorten it safely, and the cost, was not researched.
- **What happens to an SVID after its entry is deleted.** R7 read this from SPIRE's code. It has not been observed.
- **Sources read after this roadmap.** [R8](08-skill-boundaries.md) read the [Uber post](https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/) [independent] and the [Macquarie post](https://medium.com/macquarie-engineering-blog/embracing-modern-identity-with-spiffe-and-hashicorp-vault-a-macquarie-bank-journey-9f17ae748f82) [independent] from archive snapshots. Neither post changes the phase order above. [Square's ten lessons](https://static.sched.com/hosted_files/spiffespiredayna20/b7/Production%20Identity%20Day%202020%20Talk.pdf) [independent] still returns 404.
- **Official compliance text.** The [HIPAA rule text](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312) [independent] and the [SOC 2 criteria](https://www.aicpa-cima.com/resources/article/2017-trust-services-criteria-with-revised-points-of-focus-2022) [independent] were not reached. [R4](04-compliance-and-evidence-mapping.md) uses reprints. Its mapping is a reading, not audit advice.

### Open questions for Travis

1. Should the R7 comparison lab become its own Goal? R7 recommends yes, starting with rows 1, 3, 4, 5, 6 and 8. Until it runs, every testable claim here stays untested.
2. Should the lab cover X.509-SVIDs only, or JWT-SVIDs too? R7 recommends X.509 first. Node.js services and load balancers that end TLS may need JWT-SVIDs.
3. Should the lab add a vault-backed static setup? It is the stronger baseline for an enterprise, and R7 leaves it out.
4. Is Istio's built-in identity acceptable as the small team's default, given its 24 hour certificates? If every track must meet the 1 hour decision, the default becomes SPIRE.
5. Are 7 days unused and 7 days disabled the right minimum for the small team? This roadmap chose them without a source.
6. Square's ten-lessons PDF still returns 404, and the video page has no caption track. Uber and Macquarie were read from archive snapshots in [R8](08-skill-boundaries.md). Do you have the PDF?
7. Does the enterprise track need PCI DSS, HITRUST or ISO 27001? R4 covers HIPAA, SOC 2 and NIST only.
8. Should the four skills in [R8](08-skill-boundaries.md) replace the single conversion skill in [#330](https://github.com/travism26/harness-lab/issues/330)? R8 recommends the four skills, and leaves the two-service demo in [#324](https://github.com/travism26/harness-lab/issues/324) as a possible later test app.
