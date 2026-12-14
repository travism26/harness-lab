# Compliance and audit evidence mapping for SPIFFE workload identity

## Question

How does moving from static secrets to SPIFFE workload identity map to the HIPAA Security Rule, the SOC 2 Trust Services Criteria and NIST guidance, and what audit evidence could each phase produce?

**This is a reading of public texts for technical learning. It is not legal or audit advice.** Read on 2026-12-13.

## Findings

### Short answer

- NIST guidance supports the move most directly. SP 800-207A asks that each service present a "short-lived cryptographically verifiable identity credential" and gives a SPIFFE ID as an example of workload identity ([SP 800-207A, ID-SEG-REC-2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf#page=16) [independent]).
- HIPAA supports it in part. The access control standard names "persons or software programs", but the rule defines authentication as "The corroboration that a person is the one claimed" ([SP 800-66r2, sections 5.3.1 and Appendix B](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=76) [independent]).
- SOC 2 could be read only second-hand. One vendor's copy of a CC6.1 point of focus covers "Persons, infrastructure, and software" ([Teleport SOC 2 page](https://goteleport.com/docs/zero-trust-access/compliance-frameworks/soc2/) [vendor]).
- SPIRE audit logging is off by default, according to its docs, which list `audit_log_enabled` as `false` ([SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor]).

### What kind of text each framework is

- SP 800-66r2 reprints the HIPAA standards, but it "does not supplement, replace, modify, or supersede the Security Rule itself" ([SP 800-66r2, section 1.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=15) [independent]).
- Nongovernmental organizations may use SP 800-53 voluntarily ([SP 800-53r5, Authority](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf) [independent]).

### Mapping table

In every row the fourth column is `[inference]` and the fifth is `[proposal]`. **Direct** means the text names services, software or keys. **Interpretation** means this doc stretches it.

| Framework and clause | Link | What the text says | Static secret vs SPIFFE identity | Possible evidence |
|---|---|---|---|---|
| HIPAA 164.312(a)(1), access control | Direct | Allow access only to "persons or software programs that have been granted access rights" ([SP 800-66r2, 5.3.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=76) [independent]) | A shared secret proves only possession. An SVID names one service, so a policy can too. | Authorization policy, registration entries, a denied-call test |
| HIPAA 164.312(a)(1), unique user identification | Interpretation | Assign a unique identifier and trace activity "to a specific user". The rule defines a user as "A person or entity with authorized access" ([SP 800-66r2, 5.3.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=77) [independent]) | A SPIFFE ID gives a service a unique name. It does not name the human user. | Logs that carry both the SPIFFE ID and the end-user ID |
| HIPAA 164.312(b), audit controls | Interpretation | Mechanisms that "record and examine activity" in systems with ePHI ([SP 800-66r2, 5.3.2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=80) [independent]) | Logs cannot separate the holders of a shared credential. With SVIDs they can, if the receiver logs the peer ID. | Access logs with peer SPIFFE ID, log review records |
| HIPAA 164.312(d), person or entity authentication | Interpretation | Verify that "a person or entity seeking access" is the one claimed. The guide asks about access by services, vendors and APIs ([SP 800-66r2, 5.3.4](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=84) [independent]) | Mutual TLS with SVIDs verifies the calling service. The text does not say a service is an `entity`. | Attestation settings, mutual TLS settings, a rejected-caller test |
| HIPAA 164.312(e)(1), transmission security | Interpretation | Guard ePHI in transit. Encryption is an addressable specification ([SP 800-66r2, 5.3.5](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=86) [independent]) | X.509-SVIDs can serve mutual TLS. A JWT-SVID alone encrypts nothing. | TLS settings per service pair, a plaintext-refused test |
| HIPAA 164.308(a)(4), information access management | Interpretation | Policies for authorizing access. The guide says to establish, document, review and modify a right of access to a "program, or process" ([SP 800-66r2, 5.1.4](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=50) [independent]) | A registration entry is a reviewable record of who may receive an identity. | Approved change per entry, periodic entry review |
| SOC 2 CC6.1, identify and authenticate | Direct, second-hand text | "Persons, infrastructure, and software are identified and authenticated prior to accessing information assets" ([Teleport SOC 2 page](https://goteleport.com/docs/zero-trust-access/compliance-frameworks/soc2/) [vendor]) | Software is in scope, so service identity fits. | Same as HIPAA 164.312(d) |
| SOC 2 CC6.1, credentials for infrastructure and software | Direct, second-hand text | Software is "registered, authorized, and documented prior to being granted access credentials". Credentials are removed when no longer needed ([Teleport SOC 2 page](https://goteleport.com/docs/zero-trust-access/compliance-frameworks/soc2/) [vendor]) | A SPIRE registration entry exists before a workload gets its SVID, a close fit. | Entry create and delete records, removed-secret records |
| SP 800-207, tenets 2, 3 and 6 | Direct | All communication should "provide source authentication". Access is per session, and authentication is "strictly enforced before access is allowed" ([SP 800-207, 2.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf#page=15) [independent]) | An SVID supplies identity. The policy decision is separate. | Service-to-service policy, enforcement logs |
| SP 800-207, enterprise PKI | Direct | The PKI is responsible for "generating and logging certificates issued by the enterprise to resources, subjects, services and applications" ([SP 800-207, section 3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf#page=20) [independent]) | A hand-issued secret may leave no central record. A certificate authority can log each issue. | Issuance log, CA hierarchy record |
| SP 800-204, MS-SS-1 and MS-SS-4 | Direct | For APIs with sensitive data, do not authenticate with API keys alone. Service calls need mutual authentication and encryption ([SP 800-204, section 4](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204.pdf#page=26) [independent]) | The plainest text against a bare API key. Signed SVIDs are one alternative. | List of API-key-only paths, falling to zero |
| SP 800-204A, SM-DR12, 13, 16 and 18 | Direct | Root the signing certificate in the enterprise PKI. Keep lifetimes "preferably on the order of hours". Authenticate a workload before issue. Give each microservice its own identity ([SP 800-204A, section 4](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]) | These match SPIRE's upstream authority, lifetime, attestation and entry settings. | CA chain, lifetime settings, selectors per entry |
| SP 800-53r5, IA-9 | Direct | "Uniquely identify and authenticate" chosen services before they communicate ([SP 800-53r5, IA-9](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf#page=172) [independent]) | A secret shared by two services is not unique. One SPIFFE ID per service is. | Entry list checked against the service list |
| SP 800-53r5, IA-5 and IA-5(7) | Direct | Change authenticators on a set period and protect them. Unencrypted static ones "are not embedded in applications or other forms of static storage" ([SP 800-53r5, IA-5](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf#page=167) [independent]) | Environment files and config secrets are the problem case. A vault that injects secrets at run time may already meet IA-5(7). | Secret scan before and after, rotation settings |
| SP 800-53r5, AU-2 and AU-3 | Direct | Choose events to log. Records show type, time, place, source, outcome and the "Identity of any individuals, subjects, or objects/entities" ([SP 800-53r5, AU-3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf#page=94) [independent]) | The SPIFFE ID can fill the identity field for a service. | Written event list, sample records |
| SP 800-53r5, SC-12, and SP 800-57 section 9 | Direct | Manage keys from generation to destruction ([SP 800-53r5, SC-12](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf#page=334) [independent]). All long-term keys "shall be inventoried", and key access logged ([SP 800-57 part 1, section 9](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf#page=129) [independent]) | Many service secrets shrink to a few signing keys that need stronger care. | Key inventory with owners, key store access log |

### What SPIRE can show, according to its own docs

- **Entries.** A registration entry holds a SPIFFE ID, one or more selectors and a parent ID ([Registering workloads](https://spiffe.io/docs/latest/deploying/registering/) [vendor]). An export shows no approvals `[inference]`.
- **Audit log.** When enabled, each record has a `request_id` and a `status`. TLS callers are identified by `caller_id` and `caller_addr`. Local socket callers are identified by user ID, group ID and binary path ([SPIRE logging](https://raw.githubusercontent.com/spiffe/spire/main/doc/logging.md) [vendor]).
- **Audit log gaps.** Audit records go to the same output as regular logs. In Kubernetes, socket-call auditing needs `hostPID: true` on the server ([SPIRE logging](https://raw.githubusercontent.com/spiffe/spire/main/doc/logging.md) [vendor]). An administrator who runs the CLI in the pod would appear as a user ID and a path, not as a person `[inference]`.
- **Lifetimes.** Defaults are 1 hour for X.509-SVIDs, 5 minutes for JWT-SVIDs and 24 hours for the CA ([SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor]).
- **Metrics.** Metrics cover signed X.509-SVIDs, entry creation and deletion, and CA rotation ([SPIRE telemetry](https://raw.githubusercontent.com/spiffe/spire/main/doc/telemetry/telemetry.md) [vendor]). The signing counter lists no workload label, so it shows volume only `[inference]`.
- **Entry expiry.** The docs call `-entryExpiry` "a data management feature and not a security feature" ([SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor]).
- **Direct minting.** `spire-server x509 mint` issues an SVID for a SPIFFE ID given on the command line ([SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor]). So the entry list is not a complete record of issued identities `[inference]`.
- **Vault during coexistence.** Vault audit devices record all API requests and responses, but auditing is disabled on a new cluster until someone enables it ([Vault audit devices](https://developer.hashicorp.com/vault/docs/audit) [vendor]).

### Evidence by phase

The phase plan is covered by the enterprise roadmap ticket. The second column is `[proposal]` in every row.

| Phase | Evidence to keep | Text it answers |
|---|---|---|
| 1. Inventory | Secret list with owner, consumers, location and last rotation, but no secret values. Service call map. | Key inventories record owner, type, use and expiry, and "shall not include secret or private keys" ([SP 800-57 part 1, 9.2.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf#page=130) [independent]) |
| 2. Design and risk decision | Risk analysis, trust domain and CA design, naming rule, lifetime choice with its reason, list of logged events. | AU-2 asks for a rationale for the chosen events ([SP 800-53r5, AU-2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf#page=93) [independent]) |
| 3. Pilot | Entries with approvals, attestation settings, tests that reject a wrong or missing SVID, sample audit records. | Authenticate a workload before issuing its certificate ([SP 800-204A, SM-DR16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]) |
| 4. Old and new side by side | Per service pair: which method each call used, open exceptions with end dates, rollback test. | Audit records show the event, source, outcome and identity ([SP 800-53r5, AU-3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf#page=94) [independent]) |
| 5. Cutover and decommission | Secret revoked at its issuer, old credential refused in a test, secret deleted from stores, approval and date. | Terminate access that is no longer authorized ([SP 800-66r2, 5.3.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=79) [independent]) |
| 6. Operation | Entry review, CA rotation record, issuance alerts, agent ban or evict records, log retention setting. | The guide asks for regular access review, and whether access decisions are logged and retained ([SP 800-66r2, 5.1.4](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=50) [independent]) |

Until phase 5 ends, the old secret still works `[inference]`.

### Limits of the mapping

- **Silence.** A text search found no mention of SPIFFE or SPIRE in SP 800-207, 800-204, 800-204A, 800-53r5, 800-57 or 800-66r2. Only SP 800-207A names SPIFFE ([SP 800-207A, 4.6](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf#page=26) [independent]).
- **Authentication is not authorization.** SP 800-204A says identity certificates set up a secure channel but do not specify whether two services may communicate ([SP 800-204A, SM-DR17 and 18](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=22) [independent]).
- **Network rules stay.** SP 800-207A says network-tier policies "cannot be completely eliminated given current compliance requirements" ([SP 800-207A, section 3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf#page=17) [independent]).
- **Expiry does not end a connection.** Certificates are checked only at the handshake, so SP 800-204A recommends retiring connections when a certificate rotates ([SP 800-204A, SM-DR14](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]).
- **Revocation needs an explanation.** SPIRE documents revoke commands for signing authorities ([SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor]). It shows no command to revoke one workload's SVID, so a stolen one may work for its remaining lifetime `[inference]`.
- **Six-year retention.** HIPAA's six years applies to required documentation ([SP 800-66r2, 5.5.2](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf#page=94) [independent]). Whether it reaches SPIRE logs is unclear `[inference]`. SPIRE's own file rotation, if enabled, keeps 7 old files by default ([SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor]).

### Proposed HIPAA Security Rule update: not in force

- HHS proposed changes in January 2025. The latest sources found, from July 2026, report a July 2027 target for the final rule ([Alston & Bird, July 2026](https://www.alston.com/en/insights/publications/2026/07/hhs-delays-hipaa-security-rule-2027) [independent]). Its agenda status moved from "final rule stage" to "long term actions", and the authors say the dates are not firm ([Davis Wright Tremaine, July 2026](https://www.dwt.com/blogs/privacy--security-law-blog/2026/07/hhs-updates-rulemaking-timeframes) [independent]).
- As proposed, it would require an inventory of technology assets with a person accountable for each, and a map of how ePHI moves ([Crowell, NPRM summary](https://www.crowell.com/en/insights/client-alerts/ocr-issues-notice-of-proposed-rulemaking-to-modernize-the-hipaa-security-rule-and-strengthen-protections-for-health-information) [independent]). It would also require encryption in transit with limited exceptions, and more detailed audit trails ([Alston & Bird, January 2025](https://www.alston.com/en/insights/publications/2025/01/new-year-new-hipaa-security-rule) [independent]).

## Aspiration vs evidence

The evidence is thin. No source read here shows an auditor accepting SPIRE records or measures audit effort `[inference]`.

What sources show happened:

- **Anecdotal, self-reported.** An Uber engineer wrote that SPIRE "reduces the burden on audit teams". A ByteDance security manager wrote that it simplified compliance and audit, against a baseline of reviewing each platform's method separately. Neither gives a number. Both appear in the project's 2020 book, which the ByteDance author co-wrote ([Solving the Bottom Turtle](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf#page=169) [vendor]).
- **Stated intent, not results.** In a 2020 webinar Anthem, a healthcare company, said it was adopting zero trust with SPIFFE and SPIRE. The slides do not mention HIPAA or compliance ([CNCF healthcare webinar slides](https://www.cncf.io/wp-content/uploads/2020/08/SPIRE-Healthcare-Webinar-CNCF-.pdf) [vendor]).

What sources recommend, predict or market:

- **Recommended.** NIST recommends short-lived service certificates because a stolen one works only until it expires ([SP 800-204A, SM-DR13](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf#page=21) [independent]). No measurement given.
- **Recommended with a caveat.** SP 800-57 says short key lifetimes generally improve security, but frequent manual key changes "might actually increase the risk of key exposure" ([SP 800-57 part 1, 5.3.1](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf#page=48) [independent]).
- **Marketed.** The project's book says SPIRE logs "function as evidence for audits" and that auditors can be shown "no possibility of accidental oversights" ([Solving the Bottom Turtle](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf#page=101) [vendor]). The second claim is `unverified`. A wrong registration entry would break it `[inference]`.

Claims a roadmap may make, with a baseline and a test:

- **More secure: a smaller replay window.** Baseline: a static credential that works until someone rotates it. Test: copy one of each, retry hourly, and record when each is refused. `unverified` until run `[proposal]`.
- **Faster: evidence collection.** Baseline: hours to answer, from today's records, who can call a given service and who approved it. Test: time the same request after the pilot. `unverified` `[proposal]`.

## Sources

- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-66r2.pdf: HIPAA standards as reprinted, with guidance (February 2024). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf: zero trust tenets and enterprise PKI (August 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf: service identity and SPIFFE (September 2023). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204.pdf: microservice authentication (August 2019). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf: service mesh identity certificates (May 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf: controls IA-5, IA-9, AU-2, AU-3 and SC-12 (September 2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf: key lifetimes, inventory and access logging (May 2020). Read: part
- [independent] https://www.alston.com/en/insights/publications/2026/07/hhs-delays-hipaa-security-rule-2027: status of the proposed HIPAA rule (July 10, 2026). Read: full
- [independent] https://www.dwt.com/blogs/privacy--security-law-blog/2026/07/hhs-updates-rulemaking-timeframes: agenda status change for the proposed rule (July 8, 2026). Read: full
- [independent] https://www.alston.com/en/insights/publications/2025/01/new-year-new-hipaa-security-rule: content of the proposed technical safeguards (January 2025). Read: part
- [independent] https://www.crowell.com/en/insights/client-alerts/ocr-issues-notice-of-proposed-rulemaking-to-modernize-the-hipaa-security-rule-and-strengthen-protections-for-health-information: proposed asset inventory and network map. Read: part
- [vendor] https://goteleport.com/docs/zero-trust-access/compliance-frameworks/soc2/: second-hand SOC 2 points of focus (version 18.x). Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md: SPIRE defaults and commands (main branch, 2026-12-13). Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/logging.md: audit log fields and limits (main branch, 2026-12-13). Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/telemetry/telemetry.md: SPIRE metrics (main branch, 2026-12-13). Read: part
- [vendor] https://spiffe.io/docs/latest/deploying/registering/: contents of a registration entry. Read: part
- [vendor] https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf: audit claims and adopter statements (first edition, 2020). Read: part
- [vendor] https://www.cncf.io/wp-content/uploads/2020/08/SPIRE-Healthcare-Webinar-CNCF-.pdf: a healthcare company's stated plan (2020). Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/audit: Vault audit device behaviour and default. Read: part
- [independent] https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312: official technical safeguards text. Read: not reached
- [independent] https://www.aicpa-cima.com/resources/article/2017-trust-services-criteria-with-revised-points-of-focus-2022: official SOC 2 criteria. Read: not reached
- [independent] https://www.federalregister.gov/documents/2025/01/06/2024-30983/hipaa-security-rule-to-strengthen-the-cybersecurity-of-electronic-protected-health-information: official proposed rule text. Read: not reached
- [independent] https://www.hhs.gov/hipaa/for-professionals/security/hipaa-security-rule-nprm/factsheet/index.html: HHS fact sheet on the proposed rule. Read: not reached

## Unknowns

- **HIPAA text.** The [eCFR page](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312) [independent] was not reached. The wording here is what NIST reprinted in February 2024.
- **SOC 2 wording.** The [AICPA criteria](https://www.aicpa-cima.com/resources/article/2017-trust-services-criteria-with-revised-points-of-focus-2022) [independent] need an account. The wording here is a vendor's copy that does not say whether it matches the 2022 revision. Only two points of focus are mapped, because their copied text names software.
- **Proposed rule text and current status.** The [Federal Register notice](https://www.federalregister.gov/documents/2025/01/06/2024-30983/hipaa-security-rule-to-strengthen-the-cybersecurity-of-electronic-protected-health-information) [independent] and the [HHS fact sheet](https://www.hhs.gov/hipaa/for-professionals/security/hipaa-security-rule-nprm/factsheet/index.html) [independent] refused the fetch. Law firm summaries stand in. No status report after July 2026 was found. Whether the proposal covers service credentials is unknown.
- **Is a service an `entity`?** No text read here says whether HIPAA 164.312(d) covers one internal service calling another.
- **Auditor practice.** No public audit report or regulator statement about SPIFFE or SPIRE evidence was found.
- **SPIRE issuance records.** The docs read here show no sample audit record for an issued SVID. A lab should check whether one record ties SPIFFE ID, serial number, node and time together.
- **Ticket reading.** SP 800-53r5, 800-57 and 800-207A were added because they address service identity and keys. PCI DSS, HITRUST and ISO 27001 were not researched.
