# Migration patterns: running static secrets and SPIFFE side by side

## Question

Which technical patterns let services move from static-secret authentication to SPIFFE identity gradually: accepting both methods during migration, choosing library vs sidecar/proxy (Envoy/SDS) integration, and authenticating to existing vaults with SPIFFE?

Pages were read on 2026-12-13. A claim tagged only `[vendor]` rests on that project's or company's own docs. Nothing was run to confirm it.

## Findings

Short answer: run SPIRE beside the old system, let servers accept both methods, switch callers one at a time behind a flag, refuse the old secret per caller, disable it, and only then delete it. The order is a [proposal] that combines [Square's account](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] and [AWS key replacement](https://docs.aws.amazon.com/IAM/latest/UserGuide/id-credentials-access-keys-update.html) [vendor].

### Dual-mode servers

| Pattern | How it works | Watch for |
|---|---|---|
| New port for SPIFFE | Keep the old API and port, add a SPIFFE-enabled one. The [SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] recommends this because it eases rollback. | The book expects services with many client teams to run both for more than 6 months. |
| Same port, optional client certificate | Go's [`VerifyClientCertIfGiven`](https://pkg.go.dev/crypto/tls) [vendor] accepts no certificate but rejects an invalid one. Envoy also treats a client certificate as [optional by default](https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/transport_sockets/tls/v3/common.proto) [vendor]. | In Envoy, `require_client_certificate` or `match_typed_subject_alt_names` makes it mandatory. |
| JWT-SVID beside the old token | Envoy's JWT filter has [`requires_any`](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/jwt_authn_filter) [vendor]. Istio accepts two JWT types during a change if [each uses a different location](https://istio.io/latest/docs/concepts/security/) [vendor]. | A JWT-SVID is a bearer token and [can be replayed](https://raw.githubusercontent.com/spiffe/spiffe/main/standards/JWT-SVID.md) [vendor]. |
| Gateway in front of a service that cannot change | The gateway speaks SPIFFE on one side and the old method on the other, per the [SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]. | Each side authenticates only the gateway, not the real peer. |

Details that can break a same-port design:

- SPIRE's Envoy example matches SPIFFE IDs with [`match_typed_subject_alt_names`](https://spiffe.io/docs/latest/microservices/envoy/) [vendor]. In a dual-mode listener that would lock out callers with no certificate. Check the ID in a later step until cutover. [inference]
- In go-spiffe, `MTLSServerConfig` requires a client SVID and `TLSServerConfig` does not ask for one ([source](https://raw.githubusercontent.com/spiffe/go-spiffe/main/spiffetls/tlsconfig/config.go) [vendor]). An optional mode needs your own TLS configuration, so a second port is simpler in Go. [inference]
- Old callers may check the server's DNS name. SPIRE can add [DNS names to an X.509-SVID](https://github.com/spiffe/spire/blob/main/doc/spire_server.md) [vendor]. go-spiffe's `MTLSWebServerConfig` instead keeps the existing web certificate and requires a client SVID ([source](https://raw.githubusercontent.com/spiffe/go-spiffe/main/spiffetls/tlsconfig/config.go) [vendor]).

Istio's permissive mode is only a partial analogy. It accepts [plaintext and mutual TLS](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor] on one port, and by default makes no authentication or authorization check on the plaintext. It says nothing about application API keys. What carries over is the sequence: accept both, watch telemetry, go strict. [inference]

### Dual mode keeps the old risk

- While the server accepts the old secret, anyone holding a stolen copy still gets in. That risk ends only when the old path closes. [inference]
- OWASP describes the same shape for rotation: a [bounded overlap period](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent], then revocation. Set an end date and an owner first. [proposal]
- Once a caller has used only its SVID for a full observation window, refuse the old secret from that caller, even while others still use it. [proposal]
- A failed certificate check must not fall back to the old secret. Make fallback an explicit, alerted switch. [proposal]

### Proving the old path is unused

1. Give each caller its own old secret first. OWASP notes that [shared secrets](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] make the source of a compromise hard to identify. They also hide which caller is left. [inference]
2. Count requests by caller and method. The [SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] says owners should know how many clients still call the old endpoint.
3. Wait for rare jobs. The [book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] warns about batch and end-of-quarter jobs. Make the window longer than the longest known schedule. [proposal]
4. Test the refusal before enforcing it. Envoy's RBAC filter has a [shadow mode](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rbac_filter) [vendor] with a `shadow_denied` counter.
5. Disable, do not delete. AWS advises this for access keys even when [last-used data shows no use](https://docs.aws.amazon.com/IAM/latest/UserGuide/id-credentials-access-keys-update.html) [vendor], because a disabled key can be reactivated.
6. Zero use proves nothing beyond that window. The disable step is the real test. [inference]

### Library, proxy, helper and vault login compared

| Pattern | Code change | Languages | Operational cost and limits |
|---|---|---|---|
| Library | Yes. The [SPIFFE book](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] prefers it when the change is small or fits in a shared library. | Go and Java live in the SPIFFE repositories. C, C#, Python, Rust and TypeScript are [listed elsewhere](https://spiffe.io/docs/latest/deploying/libraries/) [vendor]. | No extra process per pod, but upgrades per language. [inference] |
| Envoy sidecar with SDS | None for TLS. Callers must route through the proxy. [inference] | Any. The book recommends proxies for [mixed languages or code you cannot change](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]. | One proxy per instance. If SDS fails, the port opens but [connections are reset](https://www.envoyproxy.io/docs/envoy/latest/configuration/security/secret.html) [vendor]. |
| SPIFFE Helper | None if the program reads certificate files and can reload them. | Any that does so. The [helper](https://github.com/spiffe/spiffe-helper) [vendor] writes X.509 and JWT SVIDs to disk. | Private keys sit on disk. Some servers [cannot filter by SPIFFE ID](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]. |
| Vault `spiffe` login | Login step only. [Vault Agent](https://developer.hashicorp.com/vault/docs/updates/release-notes) [vendor] can do it since 2.2.1 (2026-10-22). | Any HTTP client. | [Vault Enterprise license required](https://developer.hashicorp.com/vault/docs/auth/spiffe) [vendor]. |
| Vault or OpenBao `jwt` or `cert` login | Login step only. | Any HTTP client. | No Enterprise label on the [JWT](https://developer.hashicorp.com/vault/docs/auth/jwt) [vendor] or [certificate](https://developer.hashicorp.com/vault/docs/auth/cert) [vendor] pages. More trust setup by hand. |

- With a sidecar, SPIRE attests the proxy, not the application. The SPIRE tutorial's selector is [`k8s:container-name:envoy`](https://spiffe.io/docs/latest/microservices/envoy-x509/readme/) [vendor]. The hop between application and proxy is [plaintext](https://aws.amazon.com/blogs/containers/using-mtls-with-spiffe-spire-in-app-mesh-on-eks) [vendor].
- The book calls native integration best for [latency-sensitive services](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]. The baseline is a colocated proxy, and the claim is `unverified`. Test p50 and p99 latency for one service pair with each pattern under the same load.

### Library status today

| Library | Latest release seen | What it covers |
|---|---|---|
| go-spiffe | [v2.10.0](https://github.com/spiffe/go-spiffe/releases) [vendor], 2026-11-27 | mTLS, X.509 and JWT SVIDs, federation. Needs Go 1.26. |
| java-spiffe | [v0.10.0](https://github.com/spiffe/java-spiffe/releases) [vendor], 2026-12-11 | Both SVID types, plus KeyStore and TrustStore. [Java 8+](https://github.com/spiffe/java-spiffe) [vendor]. |
| `@jeengbe/spiffe` (TypeScript) | [2.1.1](https://jsr.io/@jeengbe/spiffe) [vendor], about October 2026 | JWT-SVIDs only at the high level. X.509 needs the raw gRPC API. |
| `spiffe` (Node.js, depot) | [v0.5.1](https://github.com/depot/node-spiffe/releases) [vendor], 2026-02-21 | A [Workload API client](https://github.com/depot/node-spiffe) [vendor]. The README shows only fetching X.509 SVIDs. |
| py-spiffe | [spiffe-tls 0.5.0](https://github.com/HewlettPackard/py-spiffe/releases) [vendor], 2026-12-11 | Both SVID types. TLS package is [experimental](https://github.com/HewlettPackard/py-spiffe) [vendor]. |

- For Node.js, use JWT-SVIDs in the application or a proxy for mTLS. In-process mTLS would need your own rotation code. [inference]
- The newest [Go](https://github.com/spiffe/go-spiffe/releases) [vendor] and [Java](https://github.com/spiffe/java-spiffe/releases) [vendor] releases re-check peers on resumed TLS sessions. In older java-spiffe, a peer could keep connecting after its ID was no longer accepted. Upgrade before relying on allow-list removal to cut off a caller. [inference]

### Kubernetes: socket and registration

- The [SPIFFE CSI driver](https://github.com/spiffe/spiffe-csi) [vendor] mounts the Workload API socket into pods, so workloads need no `hostPath` volume. The driver itself still needs `hostPath` and a privileged container. Latest seen: [v0.4.0](https://github.com/spiffe/spiffe-csi/releases) [vendor], 2026-11-24.
- Kubernetes' Baseline policy [forbids `hostPath`](https://kubernetes.io/docs/concepts/security/pod-security-standards/) [vendor], and its Restricted policy allows `csi` volumes.
- SPIRE issues an identity only to a registered workload. Create entries [by command or API](https://spiffe.io/docs/latest/deploying/registering/) [vendor], or let the [SPIRE Controller Manager](https://github.com/spiffe/spire-controller-manager) [vendor] reconcile them from `ClusterSPIFFEID` resources. Its `ClusterStaticEntry` covers workloads outside the cluster.
- Register first. Istio sidecars set up for SPIRE [never become ready](https://istio.io/latest/docs/ops/integrations/spire/) [vendor] without a matching entry.

### Logging in to an existing vault with an SVID, for secrets that remain

| Method | Trust setup | Limits |
|---|---|---|
| Vault [`spiffe`](https://developer.hashicorp.com/vault/docs/auth/spiffe/spiffe) [vendor] | One trust domain per mount. Vault fetches and refreshes the bundle, every hour if the bundle gives no hint. Takes X.509 and JWT SVIDs. | Enterprise only. New in [1.21](https://developer.hashicorp.com/vault/docs/v1.21.x/updates/release-notes) [vendor], GA 2025-10-22. JWT audience is [mount-wide](https://developer.hashicorp.com/vault/docs/auth/spiffe/spire-auth-vault) [vendor]. |
| Vault [`jwt`](https://developer.hashicorp.com/vault/docs/auth/jwt) [vendor] | Static keys, JWKS or OIDC discovery. The [SPIFFE tutorial](https://spiffe.io/docs/latest/keyless/vault/readme/) [vendor] binds a role to one SPIFFE ID through `sub`. | JWT-SVIDs only. The tutorial's OIDC route needs a public DNS record and ingress. |
| Vault [`cert`](https://developer.hashicorp.com/vault/docs/auth/cert) [vendor] | CA loaded into each role. It cannot read trusted certificates from an external source. | X.509 only. [`allowed_uri_sans`](https://developer.hashicorp.com/vault/api-docs/auth/cert) [vendor] defaults to allowing every URI. |
| OpenBao [`cert`](https://openbao.org/docs/auth/cert/) [vendor] or [`jwt`](https://openbao.org/docs/auth/jwt/) [vendor] | Similar to Vault's. | No SPIFFE method in the 2.7.x docs. The request was [closed](https://github.com/openbao/openbao/issues/25) [vendor] in October 2025. |

- With `cert`, set `allowed_uri_sans` to the exact SPIFFE ID, or any certificate from that CA could use the role. Also update the CA when SPIRE rotates it. SPIRE's default CA lifetime is [24 hours](https://github.com/spiffe/spire/blob/main/doc/spire_server.md) [vendor]. [inference]
- An OpenBao user reported that certificate login [fails without a common name](https://github.com/openbao/openbao/issues/1687) [vendor], which SPIFFE certificates lack by default. Adding a DNS name to the SPIRE entry works around it. The issue was still open.
- If a load balancer ends TLS before Vault, X.509 login works only when the proxy verifies the certificate and [forwards it](https://developer.hashicorp.com/vault/docs/auth/spiffe/spiffe) [vendor] over mutual TLS.
- SVID login removes the stored vault credential, but Vault still returns a token. HashiCorp's example role gives it [one hour](https://developer.hashicorp.com/vault/docs/auth/spiffe/spire-auth-vault) [vendor]. Against a baseline of a long-lived static token, test the gain by copying each credential to another host and timing how long it works. [proposal]

### Licensing and edition limits

- SPIFFE login needs a [Vault Enterprise license](https://developer.hashicorp.com/vault/docs/auth/spiffe) [vendor]. So does the [SPIFFE secrets engine](https://developer.hashicorp.com/vault/docs/secrets/spiffe) [vendor], which issues JWT-SVIDs to callers already logged in. After a license expires you cannot start [Vault versions released later](https://developer.hashicorp.com/vault/docs/license) [vendor]. Newer commercial keys also block any restart 60 days after expiry. Put those dates in the rollback plan. [proposal]
- [go-spiffe](https://github.com/spiffe/go-spiffe) [vendor], java-spiffe, the CSI driver, SPIFFE Helper and the controller manager are Apache-2.0. Both Node.js packages are MIT.

### Coexistence with existing PKI

- SPIRE can sign its own root or join an existing PKI through an [UpstreamAuthority plugin](https://github.com/spiffe/spire/blob/main/doc/spire_server.md) [vendor]. Options include AWS, Google Cloud, Vault and cert-manager.
- The [Vault plugin](https://github.com/spiffe/spire/blob/main/doc/plugin_server_upstreamauthority_vault.md) [vendor] also works with OpenBao. SPIRE's `ca_ttl` must not exceed Vault's PKI TTL. The plugin is not suitable for nested SPIRE that uses JWT-SVIDs.
- Joining the existing root means SPIFFE verifiers trust that root, and any system that trusts it accepts SVIDs too. Check the SPIFFE ID, not only the chain. A separate root avoids this but must be distributed. [inference]

### Steps and rollback

| Step | Move on when | Rollback |
|---|---|---|
| 1. Run SPIRE beside the old system and register workloads. | SVIDs rotate with no caller using them. Square [stress-tested rotation](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor] at this stage. | Remove entries and socket volumes, then the CSI driver. [proposal] In the other order, pods [fail to terminate](https://github.com/spiffe/spiffe-csi) [vendor]. |
| 2. Server accepts both. | Old callers see no new errors. [proposal] | Close the new port. The old one [never changed](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor]. |
| 3. Switch callers by feature flag. | Every request from that caller uses an SVID. [proposal] | Turn the flag off. [proposal] The old secret must still be deployed. |
| 4. Refuse the old secret per caller. | The window has passed with no refusals. [proposal] | Re-allow that caller only. [proposal] |
| 5. Disable the old secret. | No failures through one full job cycle. [proposal] | Re-enable it, as [AWS describes](https://docs.aws.amazon.com/IAM/latest/UserGuide/id-credentials-access-keys-update.html) [vendor] for access keys. |
| 6. Require SVIDs on the server. | Strict mode holds. [proposal] | Accept both again. Istio supports [moving in both directions](https://istio.io/latest/docs/concepts/security/) [vendor] through permissive mode. |
| 7. Delete the secret and its code. | Final step. | None. Issue a new secret and redeploy. [proposal] |

For a vault, mount the new login method beside the old one with the same policies and switch workloads one at a time. [proposal]

- First turn on audit logging, which is [off by default](https://developer.hashicorp.com/vault/docs/audit) [vendor], and count logins per method. [proposal]
- To roll back, return to the old login. For AppRole, [destroy SecretIDs](https://developer.hashicorp.com/vault/api-docs/auth/approle) [vendor] but keep the role, so a new SecretID restores access. [proposal]
- Disable the old mount last, because that [logs out everyone](https://developer.hashicorp.com/vault/docs/auth) [vendor] who used it.

For PKI, keep the old root in every trust store until its last certificate expires. Rollback then changes only the issuer. [proposal]

## Aspiration vs evidence

What sources show happened. All of it is self-reported and anecdotal, and no source measured a dual-mode migration:

- Square ran SPIRE in parallel with its own identity system, changed tooling to support both, registered all services, then used feature flags to opt services in ([2020 book chapter](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor], written by Square engineers). It was still early in the move. Its [2020 post](https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/) [independent] confirms a gradual switch. The old system already used mTLS, not static secrets.
- Indeed [turned mesh mTLS off](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent] while it changed the SPIRE socket name one cluster at a time. Only the network perimeter protected the mesh meanwhile.

What sources recommend, predict or market:

- The new-port pattern, the 6-month overlap and the legacy-client count are [book advice](https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf) [vendor], not results.
- Red Hat says a big-bang rollout is rarely feasible and suggests [application-to-database first](https://www.redhat.com/en/blog/passwordless-workload-identity-openshift) [vendor], moving clients one by one. It sells a SPIRE-based product and gives no pilot figures.
- Per-caller refusal and most rollback steps here are this document's design, untested. [proposal]

## Sources

- [vendor] https://spiffe.io/pdf/Solving-the-bottom-turtle-SPIFFE-SPIRE-Book.pdf: rollout, integration and Square chapters (2020). Read: part
- [vendor] https://docs.aws.amazon.com/IAM/latest/UserGuide/id-credentials-access-keys-update.html: key replacement. Read: full
- [vendor] https://pkg.go.dev/crypto/tls: client certificate modes. Read: part
- [vendor] https://www.envoyproxy.io/docs/envoy/latest/api-v3/extensions/transport_sockets/tls/v3/common.proto: optional client certificates. Read: part
- [vendor] https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/jwt_authn_filter: `requires_any`. Read: part
- [vendor] https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rbac_filter: shadow mode. Read: full
- [vendor] https://www.envoyproxy.io/docs/envoy/latest/configuration/security/secret.html: SDS failure mode. Read: part
- [vendor] https://istio.io/latest/docs/concepts/security/: permissive mode, JWT rule migration (1.32). Read: part
- [vendor] https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/: permissive mode (1.32). Read: full
- [vendor] https://istio.io/latest/docs/ops/integrations/spire/: registration order. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spiffe/main/standards/JWT-SVID.md: replay risk. Read: part
- [vendor] https://spiffe.io/docs/latest/microservices/envoy/: SDS setup. Read: full
- [vendor] https://spiffe.io/docs/latest/microservices/envoy-x509/readme/: sidecar tutorial. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/go-spiffe/main/spiffetls/tlsconfig/config.go: go-spiffe TLS modes. Read: part
- [vendor] https://github.com/spiffe/spire/blob/main/doc/spire_server.md: SPIRE server settings. Read: part
- [independent] https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html: overlap and revocation. Read: part
- [vendor] https://spiffe.io/docs/latest/deploying/libraries/: library list. Read: full
- [vendor] https://github.com/spiffe/spiffe-helper: file-based SVIDs. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/updates/release-notes: Vault 2.2.1. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/v1.21.x/updates/release-notes: Vault 1.21. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/auth/spiffe: method and edition (v2.x). Read: full
- [vendor] https://developer.hashicorp.com/vault/docs/auth/spiffe/spiffe: setup. Read: full
- [vendor] https://developer.hashicorp.com/vault/docs/auth/spiffe/spire-auth-vault: walkthrough. Read: full
- [vendor] https://developer.hashicorp.com/vault/docs/auth/jwt: JWT login. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/auth/cert: certificate login and its CA limit. Read: full
- [vendor] https://developer.hashicorp.com/vault/api-docs/auth/cert: `allowed_uri_sans`. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/secrets/spiffe: issuing engine. Read: full
- [vendor] https://developer.hashicorp.com/vault/docs/license: license expiry. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/audit: logging is off by default. Read: full
- [vendor] https://developer.hashicorp.com/vault/api-docs/auth/approle: SecretID endpoints. Read: part
- [vendor] https://developer.hashicorp.com/vault/docs/auth: multiple mounts, effect of disabling. Read: full
- [vendor] https://spiffe.io/docs/latest/keyless/vault/readme/: OIDC route. Read: part
- [vendor] https://openbao.org/docs/auth/cert/: OpenBao 2.7.x certificate login and method list. Read: full
- [vendor] https://openbao.org/docs/auth/jwt/: JWT login. Read: part
- [vendor] https://github.com/openbao/openbao/issues/25: closed request. Read: full
- [vendor] https://github.com/openbao/openbao/issues/1687: common name problem. Read: full
- [vendor] https://aws.amazon.com/blogs/containers/using-mtls-with-spiffe-spire-in-app-mesh-on-eks: proxy hop. Read: part
- [vendor] https://github.com/spiffe/go-spiffe: scope and license. Read: full
- [vendor] https://github.com/spiffe/go-spiffe/releases: v2.10.0. Read: part
- [vendor] https://github.com/spiffe/java-spiffe: scope and Java version. Read: full
- [vendor] https://github.com/spiffe/java-spiffe/releases: v0.10.0 and session check. Read: part
- [vendor] https://jsr.io/@jeengbe/spiffe: TypeScript package 2.1.1. Read: full
- [vendor] https://github.com/depot/node-spiffe: Node.js client scope. Read: full
- [vendor] https://github.com/depot/node-spiffe/releases: v0.5.1. Read: part
- [vendor] https://github.com/HewlettPackard/py-spiffe: Python packages. Read: full
- [vendor] https://github.com/HewlettPackard/py-spiffe/releases: spiffe-tls 0.5.0. Read: part
- [vendor] https://github.com/spiffe/spiffe-csi: driver purpose and limits. Read: full
- [vendor] https://github.com/spiffe/spiffe-csi/releases: v0.4.0. Read: part
- [vendor] https://kubernetes.io/docs/concepts/security/pod-security-standards/: volume rules. Read: part
- [vendor] https://spiffe.io/docs/latest/deploying/registering/: registration entries. Read: full
- [vendor] https://github.com/spiffe/spire-controller-manager: registration. Read: full
- [vendor] https://github.com/spiffe/spire/blob/main/doc/plugin_server_upstreamauthority_vault.md: Vault as upstream CA. Read: part
- [independent] https://developer.squareup.com/blog/providing-mtls-identities-to-lambdas/: Square's move (2020). Read: full
- [independent] https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/: Indeed's rollout (2024). Read: full
- [vendor] https://www.redhat.com/en/blog/passwordless-workload-identity-openshift: adoption advice (2026). Read: full
- [vendor] https://www.uber.com/blog/our-journey-adopting-spiffe-spire: Uber's rollout. Not read for this note. An archive snapshot of the same article is read in [R8](08-skill-boundaries.md)
- [vendor] https://www.hashicorp.com/en/blog/vault-enterprise-1-21-spiffe-auth-fips-140-3-level-1-compliance-granular-secret-recovery: 1.21 launch. Read: not reached
- [vendor] https://www.npmjs.com/package/@jeengbe/spiffe: exact release date. Read: not reached

## Unknowns

- No public source found describes a move from shared API keys to SPIFFE with both accepted at once, its length, or a rollback that was used.
- [Uber's own post](https://www.uber.com/blog/our-journey-adopting-spiffe-spire) [vendor] returned 406 to this note. [R8](08-skill-boundaries.md) later read an archive snapshot of the same article. The findings above do not use it.
- [HashiCorp's 1.21 post](https://www.hashicorp.com/en/blog/vault-enterprise-1-21-spiffe-auth-fips-140-3-level-1-compliance-granular-secret-recovery) [vendor] refused the fetch (429). Whether HCP Vault Dedicated tiers include the method was not established.
- [npm](https://www.npmjs.com/package/@jeengbe/spiffe) [vendor] refused the fetch (403), so the TypeScript release date is approximate.
- Whether Vault's `cert` method also needs a common name was not found in its docs. Test it with a default SPIRE certificate.
- No source found compares sidecar and library cost for the same service pair. Measurement is covered by the comparison-design ticket.
- C, C# and Rust library status, Windows and serverless were not checked.
- Ambiguity: the ticket names only mTLS for dual mode. JWT-SVIDs are included because Node.js and TLS-ending load balancers need them. `Each step` was read as each migration step.
