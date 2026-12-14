# Finding and ranking static service-to-service secrets before a SPIFFE migration

## Question

How can an organization find and inventory the static secrets its services use to authenticate to each other, and rank them by risk, before migrating to SPIFFE identity?

## Findings

### Short answer

- No single method finds everything. Scanners find known shapes, platform inventories find names, and traffic records find callers. [inference]
- Start from the receiving service. Ask what static credentials it accepts, then search for its callers. The key need not look like a key. [proposal]
- SPIFFE replaces a secret only when its job is to prove which workload is calling and the receiver can check an SVID, directly or through an exchange. Some database passwords and cloud keys meet that test. Encryption keys never do. [inference]

### Where the secrets live

| Location | What the sources say |
|---|---|
| Source code and git history | OWASP says many organizations hardcode secrets in source, configuration files and management tools. [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] |
| Environment variables | The Kubernetes docs say they may leak more than files do, through crash dumps. No measurement, so `unverified`. [Kubernetes](https://kubernetes.io/docs/concepts/security/security-checklist/) [vendor] |
| Kubernetes Secrets and mounted volumes | Stored unencrypted in etcd by default. Anyone who can create a Pod in a namespace can read any Secret in it. [Kubernetes](https://kubernetes.io/docs/concepts/configuration/secret/) [vendor] Values are only base64-encoded, so a manifest in git exposes them. [Kubernetes](https://kubernetes.io/docs/concepts/security/secrets-good-practices/) [vendor] |
| CI/CD variables | CircleCI's 2023 incident exposed customer environment variables, keys and tokens held on its platform. [CircleCI report](https://circleci.com/blog/jan-4-2023-incident-report/) [vendor] |
| Vault paths | The workload still needs a first credential to log in, sometimes called `credential zero`. [SPIRE](https://spiffe.io/docs/latest/spire-about/comparisons/) [vendor] |
| Container images | A 2023 study of 337,171 Docker Hub images and 8,076 from private registries found secrets in 8.5%. [RWTH Aachen study](https://arxiv.org/pdf/2307.03958) [independent] |
| Logs, chat, laptops | OWASP lists developer endpoints, application logs and SaaS providers. [OWASP NHI2](https://owasp.org/www-project-non-human-identities-top-10/2025/2-secret-leakage/) [independent] |

### Discovery methods and their blind spots

Product behavior in these rows is according to each product's own docs. [inference]

| Method | Finds | Misses |
|---|---|---|
| 1. Scan repositories with Gitleaks, TruffleHog or GitHub secret scanning | Known formats, plus some generic `key=value` text. GitHub scans all branches and history. [GitHub](https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning) [vendor] | Gitleaks does not decode encoded text or open archives unless you raise `--max-decode-depth` and `--max-archive-depth` from 0. [Gitleaks](https://github.com/gitleaks/gitleaks) [vendor] |
| 2. Scan images with Trivy or TruffleHog | Plaintext files in the image. | Trivy tries to skip base-image layers and has built-in allowed paths. [Trivy](https://trivy.dev/docs/latest/scanner/secret/) [vendor] Values injected at runtime are not in the image. [inference] |
| 3. List Kubernetes Secrets and the Pod specs that reference them | Object names, types, and which workloads mount them. | The default type `Opaque` means arbitrary data, so type does not tell you purpose. [Kubernetes](https://kubernetes.io/docs/concepts/configuration/secret/) [vendor] ConfigMaps, and values an app fetches itself, do not show up. [inference] |
| 4. List CI/CD secrets by API | Names and dates. | The API does not reveal values, so you cannot see that two entries hold the same key. [GitHub REST](https://docs.github.com/en/rest/actions/secrets) [vendor] [inference] |
| 5. List vault paths and read audit logs | Key names, and each request and response. [Vault KV](https://developer.hashicorp.com/vault/api-docs/secret/kv/kv-v2) [vendor] [Vault audit](https://developer.hashicorp.com/vault/docs/audit) [vendor] | Auditing is off on a new Vault cluster. [Vault audit](https://developer.hashicorp.com/vault/docs/audit) [vendor] A fetch does not show where the value is then sent. [inference] |
| 6. Map live traffic with Hubble or mesh metrics | Service dependency graph. [Hubble](https://docs.cilium.io/en/stable/observability/hubble/) [vendor] | Istio reports `unknown` when source information is missing. [Istio metrics](https://istio.io/latest/docs/reference/config/metrics/) [vendor] Rare jobs outside the window, and which credential was used, are missed. [inference] |
| 7. Review each receiver's authentication code and log which credential each caller presents | Custom keys with no format, and their real callers. [proposal] | Receivers nobody knows about, and callers that stay idle during the window. [inference] |

- Kubernetes `list` access to Secrets also returns their contents, so run method 3 from a short-lived, audited account. [Kubernetes](https://kubernetes.io/docs/concepts/security/secrets-good-practices/) [vendor] [proposal]
- Gitleaks is feature complete and will get only security patches. [Gitleaks](https://github.com/gitleaks/gitleaks) [vendor]

### Why shared custom API keys are missed

- The default Gitleaks `generic-api-key` rule needs a nearby word such as `key`, `token` or `secret`, a value of at least 10 characters, and entropy of 3.5. It also ignores values that contain listed stopwords such as `admin` and `account`. [Gitleaks](https://raw.githubusercontent.com/gitleaks/gitleaks/master/config/gitleaks.toml) [vendor]
- So a readable shared key, or one stored under a name like `PARTNER_HEADER`, can pass a clean scan. [inference]
- TruffleHog offers custom regex detectors, marked alpha, for generic secrets in config files that its built-in detectors "won't otherwise catch". [TruffleHog](https://github.com/trufflesecurity/trufflehog) [vendor]
- GitHub does not support validity checks for generic patterns. [GitHub patterns](https://docs.github.com/en/code-security/secret-scanning/introduction/supported-secret-scanning-patterns) [vendor] Filtering to verified results therefore hides these keys. [inference]

Ways to close the gap:

1. Take the header and variable names from method 7 and write one custom rule per receiver. [proposal]
2. Plant known test keys in a repository, an image and a manifest, and count how many each scanner finds. [proposal]
3. Use Vault's audit log to spot copies. It records a keyed hash of most string values by default. [Vault audit](https://developer.hashicorp.com/vault/docs/audit) [vendor] Equal hashes at two paths suggest one shared key. [inference]

### Which secrets SPIFFE can replace

SPIRE issues identities that workloads use to authenticate to other systems. It does not aim to store existing keys such as a database password, and it does not decide what a caller may do, according to the project. [SPIRE](https://spiffe.io/docs/latest/spire-about/comparisons/) [vendor]

The conditions below are according to each product's own docs. [inference]

| Secret | Replaceable? | Conditions |
|---|---|---|
| API key or basic auth between your own services | Yes | Both sides can get SVIDs, and the receiver still needs its own authorization rule. [Red Hat](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor] |
| Credential used to log in to a vault | Yes | Vault's `spiffe` auth method needs an Enterprise license. [Vault SPIFFE auth](https://developer.hashicorp.com/vault/docs/auth/spiffe) [vendor] A SPIFFE guide uses the `jwt` method with SPIRE's OIDC discovery instead. [SPIRE and Vault](https://spiffe.io/docs/latest/keyless/vault/readme/) [vendor] The secrets inside the vault remain. [inference] |
| Cassandra password | Yes, from 5.0 | The mTLS authenticator maps a SPIFFE ID to a role, and a fallback mode accepts passwords during the change. [CEP-34](https://cwiki.apache.org/confluence/display/CASSANDRA/CEP-34%3A+mTLS+based+client+and+internode+authenticators) [vendor] |
| PostgreSQL password | Conditional | See the list below. [inference] |
| CockroachDB password | Conditional | Mapping a certificate SAN to a SQL user is listed as Preview in v26.2. [CockroachDB v26.2](https://www.cockroachlabs.com/docs/releases/v26.2) [vendor] |
| Amazon RDS password (MariaDB, MySQL, PostgreSQL) | Conditional | RDS accepts a 15-minute IAM token instead of a password. [RDS IAM auth](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.html) [vendor] An SVID helps only after it is exchanged for AWS credentials. [inference] |
| Long-lived cloud access key | Conditional | AWS, Google Cloud and Microsoft Entra accept SVIDs in exchange for short-lived credentials. [SPIFFE](https://spiffe.io/docs/latest/spiffe-about/ecosystem/) [vendor] The AWS OIDC route needs a publicly reachable discovery endpoint. [SPIRE and AWS](https://spiffe.io/docs/latest/keyless/oidc-federation-aws/) [vendor] |
| Third-party SaaS API key | Usually not | Only if the provider accepts federation. The SPIFFE project lists a few, including Snowflake. [SPIFFE](https://spiffe.io/docs/latest/spiffe-about/ecosystem/) [vendor] |
| Storage encryption keys, signing keys | No | They protect data, not a login. OWASP treats storage encryption keys as long-lived static material. [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] [inference] |

PostgreSQL needs care:

- The PostgreSQL 19 `cert` method compares the certificate's Common Name with the database user. [PostgreSQL cert auth](https://www.postgresql.org/docs/current/auth-cert.html) [vendor]
- An X.509-SVID carries its SPIFFE ID in a URI SAN, not the Common Name. [X509-SVID standard](https://github.com/spiffe/spiffe/blob/main/standards/X509-SVID.md) [vendor]
- Integrations have typically copied a DNS SAN into the Common Name. A patch for URI SAN matching was under discussion in September and October 2026. [pgsql-hackers thread](https://www.postgresql.org/message-id/CAJcBgCeqn0QZ6ZSO9%3D9SfHn48x%3DtK47g8n_OfCe7aNPmKzo%3DzQ%40mail.gmail.com) [vendor]
- The other route exchanges a JWT-SVID at an identity provider for an OAuth token that PostgreSQL validates. [Red Hat](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor]

To sort a secret, ask four questions. Does it only prove who is calling? Can the caller get an SVID? Can the receiver, a proxy or a token exchange accept that SVID? Can the receiver map the SPIFFE ID to a permission? Any `no` means it stays in the vault for now. [proposal]

### Inventory fields

NIST's inventory rule covers cryptographic keys. Applying it to API keys is an extension. [inference]

| Field | Content | Basis |
|---|---|---|
| Secret | Reference and type, not the secret value | [NIST](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf) [independent] |
| Consumers | Every calling service, its team, and last seen use | [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] |
| Issuer | Who creates and can revoke it | [proposal] |
| Receiver | Service that checks it | [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] |
| Lifetime | Created, last rotated, expires | [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] |
| Rotation method | Automatic, manual or none, and whether two values can be valid at once | [proposal] |
| Storage | Every location where a copy was found | [proposal] |
| Owner | Accountable team and emergency contact | [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] |
| Exposure | Who can read it, and any known leak | [proposal] |
| SPIFFE verdict | Ready, conditional or no, with the blocking condition | [proposal] |
| Evidence | Method, tool version, scope and date | [proposal] |

### Risk criteria from public sources

- OWASP ties rotation frequency to privilege, exposure, provider lease policies and operational risk. [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent]
- OWASP's non-human identity list ranks risks by exploitability, prevalence, detectability and technical impact. [OWASP NHI ranking criteria](https://owasp.org/www-project-non-human-identities-top-10/2025/ranking-criteria/) [independent]
- OWASP rates long-lived secrets as severe in impact. [OWASP NHI7](https://owasp.org/www-project-non-human-identities-top-10/2025/7-long-lived-secrets/) [independent]
- OWASP rates reuse of one identity as low in impact under least privilege, and as hard to detect. [OWASP NHI9](https://owasp.org/www-project-non-human-identities-top-10/2025/9-nhi-reuse/) [independent]
- For the first move to zero trust, NIST suggests an enterprise may start with a low-risk business process. [NIST](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]

### Proposed scoring

No source validates this table. Score each factor 0 to 2 and add them, for a total of 0 to 10. Score an unknown as 2. [proposal]

| Factor | 0 | 1 | 2 |
|---|---|---|---|
| Exposure [proposal] | One audited vault path | Kubernetes Secret, CI variable or environment variable | Git, image, log or chat |
| Lifetime [proposal] | Expires within a day | Rotated on a schedule | No expiry |
| Sharing [proposal] | One consumer | Several, one team | Several teams, or the same value in production and test |
| Privilege [proposal] | Reads non-sensitive data | Writes, or reads sensitive data | Administers |
| Ownership [proposal] | Confirmed this year | Named, not confirmed | None |

- Example: an API key in environment variables (1), never rotated (2), used by three teams (2), with write access (1) and an unconfirmed owner (1) scores 7. [proposal]
- A live secret found in a public place skips the score. Rotate it now and do not wait for SPIFFE. [proposal]
- Keep the SPIFFE verdict out of the score. Migrate one low-score `ready` pair first to learn, then take `ready` secrets from the highest score down. [proposal]
- To test the table, have two people score the same 20 secrets and compare the order. [proposal]

### Assigning owners

- OWASP advises an assigned owner for every non-human identity, and periodic recertification. [OWASP NHI1](https://owasp.org/www-project-non-human-identities-top-10/2025/1-improper-offboarding/) [independent]
- Backstage requires an owner, commonly a team, for each component and API in its catalog. [Backstage](https://backstage.io/docs/features/software-catalog/descriptor-format) [vendor]
- Vault KV v2 can hold an owner in custom metadata beside the secret. [Vault KV](https://developer.hashicorp.com/vault/api-docs/secret/kv/kv-v2) [vendor] [inference]

Proposed rule:

1. The team that runs the receiver owns the secret. Each consumer's team owns its own use of it. [proposal]
2. Find the service's team from the catalog, then `CODEOWNERS`, then the deploy label, then recent committers. Ask that team to confirm. [proposal]
3. If nobody confirms by a set date, the receiver's team owns it by default and the ownership factor stays at 2. [proposal]
4. Call a secret unused only when receiver logs show no use over a full business cycle. [proposal]

## Aspiration vs evidence

What sources show happened:

- Measured: on a labeled 2023 benchmark of nine tools, Gitleaks had the best recall at 88% with 46% precision, and TruffleHog's recall was 52%. Misses came from faulty patterns, skipped file types and missing rules. [NC State comparison](https://arxiv.org/html/2307.00714v1) [independent]
- Measured: the tool with the best precision there, 75%, had 3% recall. [AssetHarvester paper](https://arxiv.org/pdf/2403.19072) [independent] Both papers share authors and predate current tool versions. [inference]
- Self-reported: Cloudflare was breached in 2023 with one service token and three service accounts it had not rotated, out of thousands, because "mistakenly it was believed they were unused". It then rotated more than 5,000 credentials. [Cloudflare report](https://blog.cloudflare.com/thanksgiving-2023-security-incident/) [independent]
- Self-reported: Monzo mapped over 9,300 connections among 1,500 services by reading code. Logging traffic its rules would have dropped exposed calls the code reader missed. [Monzo](https://monzo.com/blog/we-built-network-isolation-for-1-500-services) [independent]
- Vendor-measured: GitGuardian, which sells detection, says 58% of secrets leaked on public GitHub in 2024 were generic. [GitGuardian 2025](https://blog.gitguardian.com/the-state-of-secrets-sprawl-2025/) [vendor] It also says validation-only triage misses 46% of critical secrets. The post does not show the method. [GitGuardian 2026](https://blog.gitguardian.com/the-state-of-secrets-sprawl-2026/) [vendor]

What sources recommend, predict or market:

- NIST says a move to zero trust needs a usable asset inventory, and that a complete census may not be possible. [NIST](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf) [independent]
- The SPIFFE project says one short-lived identity can stand in for a key or password per service across its listed products. This is the project's own description. [SPIFFE](https://spiffe.io/docs/latest/spiffe-about/ecosystem/) [vendor]
- Red Hat says pilots clearly improved security compared with Kubernetes Secrets. It gives no measurement, so `unverified`. A test: time how long a copied credential keeps working in each setup. [Red Hat](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor] [proposal]

The evidence is thin. Scanner accuracy is measured on public code, and the inventory, ownership and scoring advice is recommendation, not measured outcome. [inference]

## Sources

- [independent] https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html: locations, metadata, rotation criteria, detection advice. Read: part
- [vendor] https://kubernetes.io/docs/concepts/security/security-checklist/: environment variable leakage. Read: part
- [vendor] https://kubernetes.io/docs/concepts/configuration/secret/: storage default, Pod access, Secret types. Read: part
- [vendor] https://kubernetes.io/docs/concepts/security/secrets-good-practices/: base64, `list` access. Read: full
- [vendor] https://circleci.com/blog/jan-4-2023-incident-report/: CI/CD secrets exposed. Read: part
- [vendor] https://spiffe.io/docs/latest/spire-about/comparisons/: first credential, SPIRE limits. Read: full
- [independent] https://arxiv.org/pdf/2307.03958: secrets in container images, 2023. Read: part
- [independent] https://owasp.org/www-project-non-human-identities-top-10/2025/2-secret-leakage/: where secrets leak. Read: full
- [vendor] https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning: scan scope. Read: full
- [vendor] https://docs.github.com/en/code-security/secret-scanning/introduction/supported-secret-scanning-patterns: generic pattern limits. Read: part
- [vendor] https://github.com/gitleaks/gitleaks: defaults and project status. Read: full
- [vendor] https://raw.githubusercontent.com/gitleaks/gitleaks/master/config/gitleaks.toml: generic rule. Read: part
- [vendor] https://github.com/trufflesecurity/trufflehog: custom detectors. Read: part
- [vendor] https://trivy.dev/docs/latest/scanner/secret/: image scan limits. Read: part
- [vendor] https://docs.github.com/en/rest/actions/secrets: CI secret listing. Read: part
- [vendor] https://developer.hashicorp.com/vault/api-docs/secret/kv/kv-v2: key listing, custom metadata. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/audit: audit default, keyed hash. Read: full
- [vendor] https://docs.cilium.io/en/stable/observability/hubble/: service map. Read: part
- [vendor] https://istio.io/latest/docs/reference/config/metrics/: source labels. Read: part
- [vendor] https://www.redhat.com/en/blog/passwordless-workload-identity-openshift: PostgreSQL patterns, August 2026. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/auth/spiffe: Vault SPIFFE auth, Enterprise. Read: full
- [vendor] https://spiffe.io/docs/latest/keyless/vault/readme/: JWT-SVID login to Vault. Read: part
- [vendor] https://cwiki.apache.org/confluence/display/CASSANDRA/CEP-34%3A+mTLS+based+client+and+internode+authenticators: Cassandra 5.0 mTLS. Read: full
- [vendor] https://www.cockroachlabs.com/docs/releases/v26.2: SAN mapping in Preview. Read: part
- [vendor] https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.html: 15-minute database token. Read: part
- [vendor] https://spiffe.io/docs/latest/spiffe-about/ecosystem/: software that accepts SVIDs. Read: full
- [vendor] https://spiffe.io/docs/latest/keyless/oidc-federation-aws/: public discovery endpoint. Read: part
- [vendor] https://www.postgresql.org/docs/current/auth-cert.html: PostgreSQL 19 Common Name check. Read: full
- [vendor] https://www.postgresql.org/message-id/CAJcBgCeqn0QZ6ZSO9%3D9SfHn48x%3DtK47g8n_OfCe7aNPmKzo%3DzQ%40mail.gmail.com: URI SAN patch. Read: part
- [vendor] https://github.com/spiffe/spiffe/blob/main/standards/X509-SVID.md: SPIFFE ID in the URI SAN. Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf: key inventory, section 9.2. Read: part
- [independent] https://owasp.org/www-project-non-human-identities-top-10/2025/ranking-criteria/: ranking factors. Read: full
- [independent] https://owasp.org/www-project-non-human-identities-top-10/2025/7-long-lived-secrets/: lifetime risk. Read: full
- [independent] https://owasp.org/www-project-non-human-identities-top-10/2025/9-nhi-reuse/: reuse risk. Read: full
- [independent] https://owasp.org/www-project-non-human-identities-top-10/2025/1-improper-offboarding/: ownership. Read: full
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf: inventory first, low-risk start. Read: part
- [vendor] https://backstage.io/docs/features/software-catalog/descriptor-format: required owner field. Read: part
- [independent] https://arxiv.org/html/2307.00714v1: nine scanners compared. Read: part
- [independent] https://arxiv.org/pdf/2403.19072: precision and recall of the same tools. Read: part
- [independent] https://blog.cloudflare.com/thanksgiving-2023-security-incident/: unrotated credentials. Read: part
- [independent] https://monzo.com/blog/we-built-network-isolation-for-1-500-services: caller mapping, 2019. Read: full
- [vendor] https://blog.gitguardian.com/the-state-of-secrets-sprawl-2025/: generic share. Read: full
- [vendor] https://blog.gitguardian.com/the-state-of-secrets-sprawl-2026/: validation-only gap. Read: full

## Unknowns

- No public account was found of an organization inventorying its internal API keys for a SPIFFE migration and reporting how many it missed.
- No source measures scanner recall on custom internal API keys. The published benchmarks use public repositories.
- No source says how long an inventory takes.
- It is not known whether or when PostgreSQL will ship URI SAN matching. MySQL, MongoDB, Kafka and SQL Server were not checked.
- The RDS route through an SVID is deduced from separate documents. No route was run.
- GitHub's overview says generic patterns include generic API keys, but its supported-pattern table does not list one.
- The ticket treats database passwords and third-party keys as secrets SPIFFE does not replace. This note found exceptions.
