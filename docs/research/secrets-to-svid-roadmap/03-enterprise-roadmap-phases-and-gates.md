# Enterprise roadmap: phases and gates for moving from static secrets to SPIFFE identity

## Question

What phases, entry and exit gates, roles and change-management steps let a large regulated organization that moves slowly go from static secrets to SPIFFE identity end to end, with everything buttoned up before each move?

## Findings

### Short answer

- Use eight phases: sponsorship, inventory, architecture, platform build, pilot, rollout waves, decommissioning and steady state. [proposal]
- NIST's zero trust cycle supports the order up to rollout. It goes from inventories, through policies and solutions, to a monitored first deployment and expansion ([SP 800-207 section 7.3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]).
- No source I read gives numeric exit gates, a RACI or a full decommissioning procedure for this migration. Those parts are a [proposal].

### What published practice supports

- NIST says a survey of assets, subjects, data flows and workflows must come first, and that incomplete knowledge most often leads to a business process failure ([SP 800-207](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]).
- NIST says the first move may be a low-risk process, possibly in reporting-only mode, and that old and new workflows may coexist indefinitely ([SP 800-207](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]).
- The Software Engineering Institute uses four phases: Prepare, Plan, Assess and Implement ([SEI](https://sei.cmu.edu/blog/the-zero-trust-journey-4-phases-of-implementation) [independent]).
- NIST's TLS certificate guide calls for an executive owner, a milestone plan and regular executive reviews, for example every 90 days ([SP 1800-16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.1800-16.pdf) [independent]).

### How to read the phases

- A citation marks published practice. A `[vendor]` citation is the project's or company's own description, without independent confirmation. `[proposal]` marks the author's design, including every gate number. [proposal]
- Each entry gate is the previous phase's signed exit gate plus the inputs listed. Phases 6 to 8 overlap, wave by wave. [proposal]

### Phase 1: sponsorship and governance

- **Purpose.** Get an accountable executive, whom NIST's certificate guide calls essential ([SP 1800-16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.1800-16.pdf) [independent]).
- **Inputs and entry gate.** A problem statement citing incidents or audit findings, and a candidate sponsor. [proposal]
- **Activities.** Agree who runs SPIRE servers, deploys agents, writes registration entries and repairs outages ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Deliverables.** Charter, RACI, funded plan and exception policy. [proposal]
- **Exit gate.** The charter is signed, every in-scope business unit has a named lead, and 12 months of platform staffing is funded. Approver: sponsor. [proposal]
- **Stop.** No executive accepts ownership, or no team accepts on-call duty. [proposal]

### Phase 2: inventory and risk ranking

- **Purpose.** Know each credential, owner, consumer and risk. NIST also ranks business processes at this stage ([SP 800-207](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]).
- **Inputs and entry gate.** Phase 1 exit, plus read access to vaults, repositories, clusters and authentication logs. [proposal]
- **Activities.** Build a call graph and rank by data class, exposure and client count. Methods are covered by the discovery ticket. [proposal]
- **Deliverables.** Inventory, risk tiers, pilot candidates and a list of credentials with unknown consumers. [proposal]
- **Exit gate.** All top-tier credentials and 95% of the rest have an owner and known consumers. A second scan finds under 5% new items. Approver: security. [proposal]
- **Stop.** Do not schedule a service while its consumers are unknown. [proposal]

### Phase 3: target architecture and trust domain design

- **Purpose.** Settle choices that are hard to reverse. Indeed reports that changing SPIFFE IDs is not trivial, because they appear in access rules ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **Inputs and entry gate.** Phase 2 exit, PKI policy, availability targets and the list of runtimes. [proposal]
- **Activities.** Choose trust domains, CA hierarchy, key storage, datastore and lifetimes ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Check mesh limits, because Istio requires a fixed ID format ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **Deliverables.** Design, threat model, naming standard and security impact analysis. [proposal]
- **Exit gate.** The ID format works on paper for 10 real services covering every runtime. Every high-severity threat has an owner and date. Approver: security, with PKI. [proposal]
- **Go back.** An in-scope runtime has neither an attestation method nor a gateway plan. [proposal]

### Phase 4: platform build

- **Purpose.** Run the identity service to production standard before any service depends on it. [proposal]
- **Inputs and entry gate.** Phase 3 exit, an approved change record and a separate test environment. [proposal]
- **Activities.** Run more than one SPIRE server, because one is a single point of failure ([SPIRE scaling](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]). Run agents as a Kubernetes DaemonSet ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Turn on audit logging, which is off by default ([SPIRE server reference](https://spiffe.io/docs/latest/deploying/spire_server/) [vendor]).
- **Deliverables.** Platform, runbooks, dashboards, backups and an onboarding template. [proposal]
- **Exit gate, tests.** Pass the book's failure list, including loss of database, servers, agents and upstream CA, and a CA compromise. It advises outages both shorter and longer than half the certificate lifetime ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Exit gate, numbers.** 30 days at 99.9% successful issuance in test, one timed restore, and one rehearsed upgrade and downgrade. Approver: change board. [proposal]
- **Rollback.** Downgrade agents first, then servers ([SPIRE upgrade guide](https://raw.githubusercontent.com/spiffe/spire/main/doc/upgrading.md) [vendor]).

### Phase 5: pilot

- **Purpose.** Prove the pattern and the rollback on real traffic. NIST calls a pilot a possible proving ground ([SP 800-207](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]).
- **Inputs and entry gate.** Phase 4 exit and three to five low-risk service pairs, one of which needs a proxy or gateway. [proposal]
- **Activities.** Offer the SPIFFE endpoint on a new port and keep the old one, which makes rollback easier ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Log the authentication method of each call. [proposal]
- **Deliverables.** Measured results, evidence pack and a go or no-go paper. [proposal]
- **Exit gate.** 30 production days including a month-end, no major incident caused by the change, and two rehearsed rollbacks under 15 minutes. Approver: sponsor. [proposal]
- **Rollback or stop.** Point clients back to the old endpoint, whose secret stays valid. Pause if a rollback fails. [proposal]

### Phase 6: rollout waves with both methods running

- **Purpose.** Move services by risk and dependency, with a way back. [proposal]
- **Inputs and entry gate.** Phase 5 exit. Each wave has named owners, trained on-call staff and a baseline error rate. [proposal]
- **Activities.** Start with services that have few clients. Those with many client teams should expect to run both endpoints for over six months ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). In Istio, `PERMISSIVE` mode accepts plaintext and mutual TLS, and `STRICT` accepts only mutual TLS ([Istio docs](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor]).
- **Deliverables.** For each service, a closed change record, updated inventory entry and dated removal plan. [proposal]
- **Exit gate.** Per wave, 99% of calls use SVIDs for 14 days and the error rate stays within 0.1 percentage points of baseline. For the phase, every service is migrated or has a dated exception. Approver: change board. [proposal]
- **Rollback or stop.** Revert one service or namespace to dual mode. Freeze later waves after two rollbacks in a row. Dual mode still accepts the weaker method, so security approves its end date. [proposal]

### Phase 7: decommission static secrets

- **Purpose.** Remove the old credential. Until then the old attack path stays open. [inference]
- **Inputs and entry gate.** The service has passed Phase 6, and its old credential has usage logs. [proposal]
- **Activities.** Check batch and scheduled jobs, which may run only at quarter-end or year-end ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Enforce SVID-only, disable the secret, wait, then delete it. [proposal]
- **Deliverables.** Revocation record and deletion evidence. [proposal]
- **Exit gate.** For each secret, no use for 90 days including a quarter-end, then 30 days disabled without incident. For the phase, no active in-scope secret without an exception. Approver: security. [proposal]
- **Rollback.** Re-enable during the 30 days. After deletion, recovery is an emergency change that issues a new credential. [proposal]

### Phase 8: steady-state operations

- **Purpose.** Keep the service healthy and prevent new static secrets. [proposal]
- **Inputs and entry gate.** Phase 7 exit for the first wave and a staffed on-call rota. [proposal]
- **Activities.** Upgrade servers before agents, one minor version at a time ([SPIRE upgrade guide](https://raw.githubusercontent.com/spiffe/spire/main/doc/upgrading.md) [vendor]). Watch remaining CA lifetime, which SPIRE exposes as a metric ([SPIRE telemetry](https://raw.githubusercontent.com/spiffe/spire/main/doc/telemetry/telemetry.md) [vendor]).
- **Deliverables.** Quarterly report and audit evidence. [proposal]
- **Recurring exit gate.** Each quarter: no expired exceptions, no unapproved new static secret, and one passed failure test. Approver: sponsor. [proposal]
- **Stop.** Halt onboarding if the service level is missed two months in a row. [proposal]

### Ownership

NIST's certificate guide splits duties between a central service team and system owners, with periodic audits ([SP 1800-16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.1800-16.pdf) [independent]). NIST names change advisory boards as one way to approve changes ([SP 800-53 CM-3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf) [independent]).

| Phase | Sponsor | Platform team | Service owners | Security and PKI | Compliance | Change board |
|---|---|---|---|---|---|---|
| 1 Governance [proposal] | A | R | C | R | C | I |
| 2 Inventory [proposal] | I | C | R | A | C | I |
| 3 Architecture [proposal] | I | R | C | A | C | C |
| 4 Platform build [proposal] | I | R | I | C | C | A |
| 5 Pilot [proposal] | A | R | R | C | C | C |
| 6 Rollout [proposal] | I | R | R | C | I | A |
| 7 Decommission [proposal] | I | C | R | A | C | C |
| 8 Operations [proposal] | A | R | R | C | C | C |

R does the work, A approves the exit gate, C is consulted and I is informed. The platform team never approves its own gate, in line with separation of duties ([SP 800-53 AC-5](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf) [independent]).

### Change management

- **Change record.** NIST's steps are request, record, decide if control applies, analyze, test, approve, implement, verify and close ([SP 800-128 section 3.3.2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-128.pdf) [independent]). Add the SPIFFE ID, old credential and rollback command. [proposal]
- **Pre-approval.** NIST allows pre-approved change types ([SP 800-128](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-128.pdf) [independent]). After the pilot, ask the board to pre-approve adding an SVID endpoint. Keep full review for SVID-only enforcement, secret deletion, CA changes and federation. [proposal]
- **Maintenance windows.** NIST notes that certificates are typically replaced in scheduled windows, with help-desk cover ([SP 1800-16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.1800-16.pdf) [independent]). SPIRE's default X509-SVID lifetime is one hour ([SPIRE server reference](https://spiffe.io/docs/latest/deploying/spire_server/) [vendor]). The board therefore has to approve the rotation process, not each rotation. [inference]
- **Communication.** Tell client teams 60, 30 and 7 days before an old endpoint is disabled. [proposal] Show service owners which clients still call the old endpoint ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Training.** NIST recommends on-demand material and a support desk for owners ([SP 1800-16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.1800-16.pdf) [independent]). On-call staff complete one rollback drill before their wave. [proposal]

### Coexistence with vaults and PKI

- **Keep the vault.** Many organizations still store secrets after adopting SPIFFE, and workloads can use SVIDs to log in to the vault, according to the project ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Vault's `spiffe` method needs an Enterprise license ([Vault docs](https://developer.hashicorp.com/vault/docs/auth/spiffe) [vendor]). The book uses the TLS certificate and JWT/OIDC methods instead.
- **Default CA.** SPIRE is its own self-signed CA unless an upstream authority plugin is set ([SPIRE concepts](https://spiffe.io/docs/latest/spire-about/spire-concepts/) [vendor]).
- **When to use the existing CA.** Use it when relying parties already trust the corporate root, or when policy allows only approved trust anchors. [proposal] NIST SC-17 requires only approved anchors in trust stores ([SP 800-53](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf) [independent]).
- **What the PKI team must supply.** The default SPIRE CA lifetime is 24 hours ([SPIRE server reference](https://spiffe.io/docs/latest/deploying/spire_server/) [vendor]). A manual signing ceremony per renewal does not fit that, so the upstream CA must sign automatically. [inference] Plugins cover Vault PKI, AWS, Google Cloud and cert-manager ([SPIRE server reference](https://spiffe.io/docs/latest/deploying/spire_server/) [vendor]).
- **Containment.** A hardened upstream CA does not limit what a compromised SPIRE server can issue ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Plugin limit.** The Vault upstream plugin is not suited to nested SPIRE where JWT-SVIDs are used ([plugin docs](https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_server_upstreamauthority_vault.md) [vendor]).
- **Circular dependency.** If Vault signs SPIRE's CA and accepts SVIDs, test a cold start of both in Phase 4. [proposal]

### Federation

- **When it is needed.** The project names separately administered divisions, separate staging and production roots, and different organizations ([SPIRE scaling](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]).
- **When it is not.** Several clusters or clouds alone do not, because nested SPIRE can keep them in one trust domain ([SPIRE scaling](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]). Indeed runs one trust domain with a root and per-cluster intermediates ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **Controls.** Relationships are one-way, so mutual authentication needs two. The specification forbids merging bundles and calls the configuration highly sensitive to tampering ([SPIFFE Federation](https://spiffe.io/docs/latest/spiffe-specs/spiffe_federation/) [vendor]).
- **Gate.** Both security teams sign. They verify endpoint details through a second channel and test that an unlisted foreign ID is refused. Rollback deletes the foreign bundle. Defer federation until after the pilot unless a pilot pair needs it. [proposal]

### Metrics to report

- **Every phase from 5 on.** Share of calls using SVIDs, active static secrets by risk tier, overdue exceptions, issuance success and time to roll back. [proposal]
- **Value claims.** Record current onboarding time and credential lifetime in Phase 2. Without that baseline, a faster or more secure claim stays `unverified`. Test design is covered by the comparison ticket. [proposal]

## Aspiration vs evidence

### What sources show happened

All of this is self-reported and anecdotal. No source measures a gated program. [inference]

- Square engineers say they ran SPIRE in parallel with the old identity system, made tooling support both, registered all services, then opted services in slowly with feature flags. In 2020 they were still early in the migration ([SPIFFE book, chapter 10](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- Indeed reports over a year of production use and a fleet of 3,000 pods. It temporarily disabled mesh mutual TLS while it changed a socket name one cluster at a time ([Indeed, 2024](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- An open banking platform reports mutual TLS on all services within a five-month platform migration. It used Linkerd, not SPIRE, for 50+ microservices. The author is also a Linkerd Ambassador ([CNCF guest post](https://cncf.io/blog/2022/02/23/operating-multiple-high-density-bare-metal-clusters-in-a-highly-regulated-industry) [independent]).

### What sources recommend, predict or market

- The NIST and SEI phase models are recommendations without outcome data in the parts read ([SP 800-207](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent], [SEI](https://sei.cmu.edu/blog/the-zero-trust-journey-4-phases-of-implementation) [independent]).
- A large US health insurer predicted that SPIFFE with other zero trust tools would cut system provisioning from three months to under two weeks. The baseline is its own earlier process, and the 2020 forecast is `unverified` ([SPIFFE book, chapter 10](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Timing the same request type before and after would test it. [proposal]
- A vendor of a competing product puts SPIRE deployment at about 6 months for simple environments and 12 to 24 months for complex ones. It offers no measurements, so treat it as `unverified` ([Aembit article](https://cloudsecurityalliance.org/articles/everyone-wants-spiffe-almost-no-one-can-afford-to-build-it-right) [vendor]).

## Sources

- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf: zero trust migration steps, 2020. Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.1800-16.pdf: certificate program governance, 2020. One author worked for a certificate vendor. Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-128.pdf: change control steps, August 2011. Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf: controls AC-5, CM-3 and SC-17. Read: part
- [independent] https://sei.cmu.edu/blog/the-zero-trust-journey-4-phases-of-implementation: four-phase zero trust model, June 2022. Read: full
- [vendor] https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf: rollout planning, SPIRE design and adopter accounts, 2020. Read: part
- [vendor] https://spiffe.io/docs/latest/spire-about/spire-concepts/: default CA behavior. Read: part
- [vendor] https://spiffe.io/docs/latest/planning/scaling_spire/: topologies and reasons to federate. Read: full
- [vendor] https://spiffe.io/docs/latest/deploying/spire_server/: defaults and plugin list, read December 2026. Read: part
- [vendor] https://spiffe.io/docs/latest/spiffe-specs/spiffe_federation/: federation lifecycle and security. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/upgrading.md: upgrade and downgrade order, main branch. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/telemetry/telemetry.md: CA lifetime metrics, main branch. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_server_upstreamauthority_vault.md: Vault plugin limit, main branch. Read: full
- [vendor] https://developer.hashicorp.com/vault/docs/auth/spiffe: Enterprise license requirement, Vault 2.x docs. Read: part
- [vendor] https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/: permissive and strict modes, Istio 1.32. Read: full
- [independent] https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/: adopter topology and rollout problems, July 2024. Read: full
- [independent] https://cncf.io/blog/2022/02/23/operating-multiple-high-density-bare-metal-clusters-in-a-highly-regulated-industry: mutual TLS at a regulated financial platform, February 2022. Read: full
- [vendor] https://cloudsecurityalliance.org/articles/everyone-wants-spiffe-almost-no-one-can-afford-to-build-it-right: duration estimates written by Aembit. Read: part
- [independent] https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/: adopter journey from the ticket. Not read for this note. An archive snapshot is read in [R8](08-skill-boundaries.md)

## Unknowns

- **Uber's account.** This note was written without the post. The live URL refused the fetch ([Uber](https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/) [independent]). [R8](08-skill-boundaries.md) later read an archive snapshot. The phases above do not use that post. Conference slides from another large adopter returned 404.
- **Regulated evidence.** I found no public account of a hospital, insurer or bank completing this migration with its change records, gates or audit results.
- **Durations.** I found no measured duration for any phase, so there is no calendar.
- **Thresholds.** I found no published basis for the gate numbers.
- **Decommissioning.** I found no adopter reporting how many secrets it deleted or how long it ran both methods.
- **Versions.** SPIRE main-branch pages may differ from a deployed release.
- **Ticket reading.** I covered SPIRE and did not compare commercial issuers. I treated a gate as one signed decision per phase, or per wave in Phase 6.
