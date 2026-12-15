# Landscape and prior art for moving from static secrets to SPIFFE identity

## Question

What have organizations publicly reported about moving service-to-service authentication from static secrets or manually distributed certificates to SPIFFE/SPIRE, and what migration guidance do the SPIFFE project, CNCF and vendors publish? Sources were read in December 2026.

## Findings

### Short answer

- No source I could read documents a company moving its internal service-to-service calls from static secrets to SVIDs from start to finish. Most detailed accounts start from an existing certificate or identity system. [inference]
- One personal account comes closest. It reports a finished SPIRE and mTLS rollout over about 60 services, but it does not name the company, and only a few of the old credentials were long-lived keys ([personal account, March 2026](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent]).
- The clearest static-secret case from a named company is Square, and it covers calls to AWS, not calls between its own services. Applications had used static AWS keys held in a secrets manager ([Square, AWS OIDC with SPIFFE](https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/) [independent]).
- Where adopters describe a cutover, it is gradual. Methods include feature flags, proxies, shadow policies and letting each owner move. [inference]
- Public guides exist, but each covers part of the path. None joins secret discovery, dual running and secret deletion for service-to-service calls. [inference]

### Adopter comparison

All results are self-reported by the adopter or repeated from its talk. The last column is my judgment of the evidence. [inference]

| Source | Organization | Starting state | Approach | Reported results | Lessons | Evidence |
|---|---|---|---|---|---|---|
| [Square, AWS OIDC, Aug 2021](https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/) [independent] | Payments company | **Static secrets.** AWS keys pasted into files and stored in Keywhiz. Some were unchanged for years | Exchange a JWT-SVID for AWS credentials. Owners add a role to the app manifest | Generally available internally, migration still under way, no major issues | Make the change a small config edit, publish a guide, let owners move themselves | Anecdotal |
| [SPIFFE book, Square chapter, 2020](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] | Same company, internal calls | **Existing mTLS.** Homegrown service identity | SPIRE in parallel, tooling supports both, register all services, then feature flags | Cloud and data center services connected. Still early in the migration | Registering everything first allowed a rotation stress test before cutover | Anecdotal |
| [Indeed, July 2024](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent] | Job site | **Mixed.** Shared API keys for cloud and SaaS access. A legacy service mesh internally | Nested SPIRE, X.509-SVIDs for Istio mTLS, JWT-SVIDs for AWS and Confluent | In production for over a year, 3000 pods | Test third-party limits with many SPIRE servers, not one | Secret counts measured, outcomes anecdotal |
| [SPIFFE Community Day recap, 2020](https://spiffe.io/blog/2020-06-18-spiffe-community-day-spring-2020/) [vendor] and [Kafka slides, 2020](https://www.slideshare.net/LevaniKokhreidze/securing-kafka-with-spiffe-transferwise) [independent] | Money transfer company (TransferWise) | **Shared secrets**, per the recap. **Long-lived client certificates** for Kafka, per the slides | Envoy beside each Kafka client, with certificates from SPIRE | No client code change, no long-lived certificates to manage | Diverse clients were the hard part of the old setup | Anecdotal |
| [Uber and Anthem interview, 2021](https://softwareengineeringdaily.com/wp-content/uploads/2021/03/SED1223-Derek-Edwards.pdf) [vendor] and [KubeCon recap, Nov 2025](https://blog.gitguardian.com/kubecon-2025) [independent] | Ride-hailing company (Uber) | **Existing identity platform**, built in-house | Client libraries first, then Envoy proxies | Stable for a year and a half by March 2021. The library approach stalled at about 10% adoption | Scale SPIRE before onboarding many teams. Use proxies when languages vary | 10% is a figure from a secondhand recap |
| [SPIFFE book, Pinterest chapter, 2020](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] | Social media company | **Existing certificates.** Host-based X.509, plus separate schemes per system | Kubernetes first, then the rest | Nearly every service has a standard name | Host identity did not fit multi-tenant clusters | Anecdotal |
| [SPIFFE book, ByteDance chapter, 2020](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] | Social media company | **Mixed existing systems.** PKI, JWT, Kerberos, OAuth and custom frameworks | One identity layer built on SPIRE | Faster deployment and simpler audit claimed, no numbers | Code-level ties to old frameworks slowed change | Anecdotal |
| [Uber and Anthem interview, 2021](https://softwareengineeringdaily.com/wp-content/uploads/2021/03/SED1223-Derek-Edwards.pdf) [vendor] | Health insurer's AI group (Anthem) | **Greenfield.** Manual identities were tried first | SPIFFE in the platform from the start, federation with partners | Repeatable partner pattern | Debugging tools and the change in mindset were harder than the technology | Anecdotal |
| [KubeCon recap, Nov 2025](https://blog.gitguardian.com/kubecon-2025) [independent] and [SPIRE case studies](https://spiffe.io/docs/latest/spire-about/case-studies/) [vendor] | Insurer (State Farm) | **Ad hoc secrets**, per the recap. **A bespoke SPIRE deployment**, per the project page | Nested SPIRE with External Secrets Operator. Workloads shifted between regions as certificates renewed | Gradual cutover worked | Cache limits, port naming and cross-account IAM caused trouble | Anecdotal, secondhand |
| [Personal account, March 2026](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent] | Unnamed company, about 60 services | **Mixed.** Network rules, some IAM roles and a few long-lived API keys | SPIRE, Envoy and policy rules, all enforced from the first day | Planned six months, took nine. Credential incidents fell from 3.2 to 0.4 a month. Deploys fell 34% | Start in log-only mode and measure first | Numbers given, but one author, unverifiable, weak baseline |

Three starting points need care:

- **Anthem.** The book chapter describes a shift away from long-lived passwords and bearer tokens ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). The group's head of engineering later called the work "very much greenfield work in a lot of ways" ([interview](https://softwareengineeringdaily.com/wp-content/uploads/2021/03/SED1223-Derek-Edwards.pdf) [vendor]). It is weak evidence for converting running services. [inference]
- **Square.** Its internal calls had used mTLS "for years" before SPIRE ([Square, Lambda identities, 2020](https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/) [independent]). Teams with no mTLS have an extra step that Square did not face. [inference]
- **Block.** A 2025 recap says its team went from plaintext keys in Git to X.509 and SPIRE, but gives no steps or numbers ([Workload Identity Day Zero recap](https://blog.gitguardian.com/workload-identity-day-zero-atlanta) [independent]).

Indeed measured its secrets before building. Half of its AWS IAM keys could reach some restricted data, and it found roughly eight times as many stored secrets as unique keys ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]). Methods for this step are covered by the discovery ticket.

### Coexistence approaches

- **Two identity systems, switched per service.** Square ran SPIRE beside its old system and opted services in with feature flags ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Observe, then enforce.** Uber used Envoy's RBAC shadow mode to draft policies from real traffic, then let teams promote them. Operators had a switch to disable the system quickly ([KubeCon recap](https://blog.gitguardian.com/kubecon-2025) [independent]).
- **Sidecars for old software.** Uber retrofitted authentication into legacy infrastructure with sidecars ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Keep the secrets manager and change how services log in to it.** Pinterest's Knox accepts SPIFFE X.509 documents ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Square extended Keywhiz the same way, so each application reads only its own secrets ([Square, secrets for Lambda, 2021](https://developer.squareup.com/blog/expanding-secrets-infrastructure-to-aws-lambda/) [independent]).
- **Two endpoints.** The book advises adding SPIFFE-enabled APIs on new ports, and keeping the old ones for rollback. It tells service teams with clients from many other teams to expect to run both for more than six months ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). This is advice, not an adopter's measured time.
- **Gateways between SPIFFE and non-SPIFFE areas.** Each side then authenticates the gateway, not the workload behind it ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Accept both during the move.** According to Istio's docs, `PERMISSIVE` mode accepts plaintext and mTLS, and `STRICT` accepts only mTLS. Plaintext traffic gets no authentication or authorization checks by default ([Istio mTLS migration](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor]).

### Reported pitfalls

- **Third-party key limits.** Each SPIRE server has its own JWT signing key. Indeed found that AWS accepted about 100 keys and Confluent only a handful, and neither documented it. The single-server proof of concept had passed ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **A security gap during cutover.** Istio required a fixed socket name. Indeed turned mesh mTLS off while it changed clusters one at a time, and relied on the network perimeter meanwhile ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **SPIFFE ID format.** Istio expects one ID layout. Changing IDs later means changing every access rule that names them ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **Agent eviction.** Disk pressure evicted SPIRE agents until Indeed set storage requests and limits ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- **Forgotten callers.** Uber enabled authentication on some services, then found callers in batch and build environments that had no clear way to get an identity ([interview](https://softwareengineeringdaily.com/wp-content/uploads/2021/03/SED1223-Derek-Edwards.pdf) [vendor]). The book gives a matching warning about quarter-end and year-end jobs ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- **Library rollouts.** Uber's needed thousands of engineers to change code in many languages ([KubeCon recap](https://blog.gitguardian.com/kubecon-2025) [independent]).
- **Serverless.** In 2020 SPIRE did not support Lambda. Square built its own issuer of SPIFFE-compatible certificates with a 24-hour life ([Square, Lambda identities](https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/) [independent]). SPIRE later added serverless support through SVID Store plugins ([graduation proposal, 2022](https://raw.githubusercontent.com/cncf/toc/de9ab36/proposals/graduation/spiffe_spire.md) [vendor]).
- **Staffing.** Uber's engineer said someone with deeper security expertise must run the platform and explain it to others ([interview](https://softwareengineeringdaily.com/wp-content/uploads/2021/03/SED1223-Derek-Edwards.pdf) [vendor]).

### Published migration guides

| Guide | What it says to do | What it assumes or leaves out |
|---|---|---|
| [SPIFFE book, chapter 5](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] | Get buy-in, instrument old and new endpoints, enable CI/CD and platform tools early, start with services that have few connections, turn off old endpoints last | Dates from 2020. Its preparation table covers workloads, trust domains and languages, not a list of existing secrets |
| [Defakto, Migration](https://d.defakto.security/ledger/remediations/migration.md) [vendor] | Review the secret, create trust in the provider, change the workload, verify, monitor the old secret, delete it | Needs Defakto's Mint and a provider with workload identity federation. Lists AWS and Entra for Kubernetes workloads, and Anthropic and OpenAI for agent platforms |
| [Red Hat, Aug 2026](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor] | Start with application-to-database calls, move clients one by one, change the database's own identity last | Assumes OpenShift and a database that accepts certificates or tokens |
| [Istio mTLS migration](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor] | Accept both, find plaintext callers, lock down by namespace, then the mesh | Starts from plaintext, not from secrets. Needs sidecars |

- Defakto's supported list covers calls to cloud and AI providers. It does not describe replacing a secret shared between two internal services. [inference] from [Defakto, Migration](https://d.defakto.security/ledger/remediations/migration.md) [vendor].
- Defakto has a separate path for unused secrets: deactivate after 60 days without use. It lists only Anthropic and OpenAI ([Defakto, Deactivation](https://d.defakto.security/ledger/remediations/deactivation.md) [vendor]).
- The SPIFFE site's documentation menu lists install, integration and architecture pages, and no migration guide ([SPIRE docs menu](https://spiffe.io/docs/latest/spire-about/case-studies/) [vendor]). The book is the project's closest equivalent. [inference]

### CNCF maturity and scale

- SPIRE joined CNCF on March 29, 2018, became incubating on June 22, 2020, and graduated on August 22, 2022 ([CNCF, SPIRE](https://www.cncf.io/projects/spire/) [vendor]). CNCF announced it on September 20, 2022, citing adoption, governance, security reviews and a Cure53 audit ([CNCF announcement](https://www.cncf.io/announcements/2022/09/20/spiffe-and-spire-projects-graduate-from-cloud-native-computing-foundation-incubator/) [vendor]).
- The project's proposal says the largest known deployment exceeds 1,000,000 nodes. It names no operator. It also says the audit found one high and one medium severity issue, both fixed ([graduation proposal](https://raw.githubusercontent.com/cncf/toc/de9ab36/proposals/graduation/spiffe_spire.md) [vendor]).
- ByteDance reported securing hundreds of thousands of workloads ([CNCF announcement](https://www.cncf.io/announcements/2022/09/20/spiffe-and-spire-projects-graduate-from-cloud-native-computing-foundation-incubator/) [vendor]).
- Graduation shows project health and production use. It does not show that migrating is quick or cheap. [inference]

## Aspiration vs evidence

**What sources show happened.** The evidence is thin. It is mostly anecdotal and written by the teams that did the work. [inference]

- Measured, by the adopter: Indeed's counts of risky keys and duplicated secrets. These describe the problem before the change, not the result ([Indeed](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent]).
- Anecdotal: parallel running worked at Square, whose migration was still early in 2020 ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]).
- Anecdotal: replacing static AWS keys went smoothly at Square, with no count of keys removed ([Square, AWS OIDC](https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/) [independent]).
- Anecdotal: Uber's library rollout stalled and proxies replaced it ([KubeCon recap](https://blog.gitguardian.com/kubecon-2025) [independent]).
- One account gives before-and-after numbers: 3.2 credential incidents a month before and 0.4 after, $84K a year for tooling, and about $340K of lost engineering time in the first year, which is an estimate. The author says most incidents were internal, such as policy violations, and that the deploy baseline was not clean. Other policy changes shipped at the same time, so the effect of SPIRE alone is unknown ([personal account, March 2026](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent]).
- No named adopter in this doc gives an incident count, a total duration or a total cost. [inference]

**What sources recommend, predict or market.** The tests below are mine. [proposal]

- **Faster, forecast.** Anthem expected provisioning to fall from three months to under two weeks "in most scenarios", using SPIFFE and other technologies ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). Baseline: its manual ticket and review process. Test: time from request to first authenticated call, before and after. `unverified`
- **Cheaper, projection.** The book projects 530 developer hours saved a year, with no source beside its table ([SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]). The figure is its own inputs multiplied: 200 components at 2.65 hours each. [inference] Baseline: 3 hours per component. Test: log those hours for real services. `unverified`
- **More secure.** Square compares short-lived AWS credentials with keys that were rarely rotated ([Square, AWS OIDC](https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/) [independent]). Test: compare the age of the oldest valid credential and the number of static keys before and after. The security gain itself is `unverified`.
- **Less work.** Red Hat reports a clear drop in operational burden in customer pilots, without numbers ([Red Hat](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor]). It names Kubernetes Secrets as the thing replaced, so that is the likely baseline. Test: count rotation tickets per quarter. `unverified`
- **Time to deploy.** Defakto says small SPIRE deployments take 6 to 12 months and complex ones 12 to 24, with an expert team ([Defakto blog, Nov 2023](https://www.defakto.security/blog/simplifying-spiffe-accessible-workload-identity-with-spirl/) [vendor]). It sells an alternative to SPIRE and shows no data. An article by an employee of another vendor, Aembit, repeats the figures, so it is not a second confirmation ([CSA article, Oct 2026](https://cloudsecurityalliance.org/articles/everyone-wants-spiffe-almost-no-one-can-afford-to-build-it-right) [vendor]). `unverified`

## Sources

- [independent] https://developer.squareup.com/blog/aws-oidc-authentication-with-spiffe/: replacing static AWS keys, August 26, 2021. Read: full
- [independent] https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/: existing mTLS and serverless certificates, August 25, 2020. Read: full
- [independent] https://developer.squareup.com/blog/expanding-secrets-infrastructure-to-aws-lambda/: secrets manager that accepts SPIFFE identities, August 4, 2021. Read: part
- [independent] https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/: secret counts, design and pitfalls, July 3, 2024. Read: full
- [independent] https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent: one architect's account with before and after numbers, March 25, 2026, on an open publishing site. Read: full
- [vendor] https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf: five adopter chapters and rollout guidance, first edition 2020. Read: part
- [vendor] https://softwareengineeringdaily.com/wp-content/uploads/2021/03/SED1223-Derek-Edwards.pdf: Uber and Anthem interview, March 2021. The Uber speaker also maintains SPIRE. Read: full
- [independent] https://blog.gitguardian.com/kubecon-2025: secondhand recap of Uber and State Farm talks on a security vendor's blog, November 20, 2025. Read: part
- [independent] https://blog.gitguardian.com/workload-identity-day-zero-atlanta: secondhand recap of a Block talk, November 21, 2025. Read: part
- [independent] https://www.slideshare.net/LevaniKokhreidze/securing-kafka-with-spiffe-transferwise: Kafka slides, 2020. Only slide text in the page was read, not diagrams. Read: part
- [vendor] https://spiffe.io/blog/2020-06-18-spiffe-community-day-spring-2020/: summary of the TransferWise talk. Read: part
- [vendor] https://spiffe.io/docs/latest/spire-about/case-studies/: list of adopter talks and the docs menu. Read: full
- [vendor] https://d.defakto.security/ledger/remediations/migration.md: static secret migration steps. Read: full
- [vendor] https://d.defakto.security/ledger/remediations/deactivation.md: unused secret steps. Read: full
- [vendor] https://www.defakto.security/blog/simplifying-spiffe-accessible-workload-identity-with-spirl/: SPIRE deployment time claim, November 7, 2023. Read: full
- [vendor] https://www.redhat.com/en/blog/passwordless-workload-identity-openshift: database-first adoption, August 24, 2026. Read: part
- [vendor] https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/: permissive to strict mTLS, Istio 1.32.1 docs. Read: part
- [vendor] https://www.cncf.io/projects/spire/: maturity dates. Read: part
- [vendor] https://www.cncf.io/announcements/2022/09/20/spiffe-and-spire-projects-graduate-from-cloud-native-computing-foundation-incubator/: graduation announcement. Read: full
- [vendor] https://raw.githubusercontent.com/cncf/toc/de9ab36/proposals/graduation/spiffe_spire.md: graduation proposal, 2022. Read: full
- [vendor] https://cloudsecurityalliance.org/articles/everyone-wants-spiffe-almost-no-one-can-afford-to-build-it-right: critique by a vendor employee, October 28, 2026. Read: part
- [independent] https://www.uber.com/us/en/blog/our-journey-adopting-spiffe-spire/: Uber's main write-up. Not read for this note. Read later in [R8](08-skill-boundaries.md), from an archive snapshot
- [independent] https://medium.com/macquarie-engineering-blog/embracing-modern-identity-with-spiffe-and-hashicorp-vault-a-macquarie-bank-journey-9f17ae748f82: bank case with Vault. Not read for this note. Read later in [R8](08-skill-boundaries.md), from an archive snapshot
- [independent] https://static.sched.com/hosted_files/spiffespiredayna20/b7/Production%20Identity%20Day%202020%20Talk.pdf: Square's ten lessons. Read: not reached (404 again on 2026-12-15; see [R8](08-skill-boundaries.md))
- [independent] https://static.sched.com/hosted_files/colocatedeventsna2025/eb/From%20Adoption%20to%20Innovation%20LinkedIn%E2%80%99s%20SPIRE%20Journey.pdf: LinkedIn slides. Read: not reached

## Unknowns

- **Adopter accounts not used here.** This note was written without the Uber post or the Macquarie post. [R8](08-skill-boundaries.md) later read both from archive snapshots and left the findings above as they are. The [Square lessons](https://static.sched.com/hosted_files/spiffespiredayna20/b7/Production%20Identity%20Day%202020%20Talk.pdf) [independent] and [LinkedIn slides](https://static.sched.com/hosted_files/colocatedeventsna2025/eb/From%20Adoption%20to%20Innovation%20LinkedIn%E2%80%99s%20SPIRE%20Journey.pdf) [independent] returned 404, and the Square PDF still did on 2026-12-15. This note therefore has no list of Square's own lessons.
- **Talks.** Most adopter accounts are videos, which I did not watch. Coinbase, GitHub, State Farm and TransferWise may give starting states, timelines or incidents there.
- **Finished migrations.** I found no public statement that an adopter retired its last old credential. The only total duration is nine months, from an account that does not name the company ([personal account, March 2026](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent]).
- **The 10% figure.** The recap does not define it as services, calls or teams, and does not date it.
- **Survivorship.** Public accounts come from adopters that continued. I found no public account of an abandoned rollout.
- **Organization size.** The adopters are mostly large engineering organizations. I found no detailed account from a small team.
- **Ticket wording.** The ticket asks about service-to-service authentication. I included calls to cloud and SaaS providers and labeled them, because the best static-secret evidence is there. Block and Square are related companies, so I do not count Block as a separate adopter.
