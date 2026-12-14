# Fast-team playbook: static secrets to SPIFFE identity

## Question

What is the shortest safe path for a small team to move service-to-service authentication from static secrets to SPIFFE identity, and which enterprise steps can it skip or defer?

## Findings

### Short answer

- Move one service pair at a time. Issue attested identities, require mTLS, allow only the named caller, prove that two bad callers are rejected, then revoke the secret. [proposal]
- If both services run in one Kubernetes cluster, start with Istio's built-in SPIFFE identity. Use SPIRE when workloads run outside the cluster, need the SVID inside the application, or need stronger attestation. [proposal]
- Defer federation, replicas, hardware-held CA keys and change boards. Do not defer attestation, authorization, rollback or revoking the old secret. [proposal]

### Mesh or SPIRE

| Question | Istio built-in identity | SPIRE |
|---|---|---|
| Is it SPIFFE? | Yes, according to its docs: service authentication is SPIFFE via mTLS certificates [Istio data plane modes](https://istio.io/latest/docs/overview/dataplane-modes/#layer-4-vs-layer-7-features) [vendor] | Yes, it is the project's own issuer [SPIRE concepts](https://spiffe.io/docs/latest/spire-about/spire-concepts/) [vendor] |
| Application change | None required, per [Istio security](https://istio.io/latest/docs/concepts/security/#authentication) [vendor] | Use a library, as in the [go-spiffe mTLS example](https://raw.githubusercontent.com/spiffe/go-spiffe/main/examples/spiffe-tls/README.md) [vendor], or a proxy |
| What is attested | Kubernetes namespace and service account [Istio and SPIRE](https://istio.io/latest/docs/ops/integrations/spire/) [vendor] | The node, then the workload, through plugins [SPIRE concepts](https://spiffe.io/docs/latest/spire-about/spire-concepts/#attestation) [vendor] |
| Default certificate life | 24 hours [pilot-discovery reference](https://istio.io/latest/docs/reference/commands/pilot-discovery/) [vendor] | 1 hour for X.509 [SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md) [vendor] |
| Main limit | Ambient mode is listed as stable for a single cluster only [Istio data plane modes](https://istio.io/latest/docs/overview/dataplane-modes/) [vendor] | It has no authorization policy of its own [SPIFFE comparisons](https://spiffe.io/docs/latest/spire-about/comparisons/#authorization-policy-engines) [vendor] |

The mesh looks shorter because it brings the CA, the mTLS proxy and the allow rule together, and the code does not change. [inference] No source I found timed both, so this is `unverified`. To test it, convert the same pair both ways and record engineer hours from an empty cluster to both rejection tests passing.

Two cautions apply:

- Istio is not always quick. One company put an engineer on Kuma and Istio full-time for over six months and did not reach the confidence it needed, then had Linkerd working in days [Mezmo case study](https://www.cncf.io/case-studies/mezmo-client/) [vendor].
- Linkerd gives automatic mTLS bound to the service account [Linkerd mTLS](https://linkerd.io/2/features/automatic-mtls/) [vendor]. Its policy examples use names such as `webapp.booksapp.serviceaccount.identity.linkerd.cluster.local`, not SPIFFE IDs [Linkerd policy reference](https://linkerd.io/2/reference/authorization-policy/) [vendor].

### Do not ship the SPIRE quickstart

The [Kubernetes quickstart](https://spiffe.io/docs/latest/try/getting-started-k8s/) [vendor] gives no verdict on its fitness for production. The word "production" does not appear on the page. Change these settings [inference]:

| Quickstart setting | Why it matters | Change |
|---|---|---|
| SQLite datastore, in the [server config](https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/server-configmap.yaml) [vendor] | "While convenient for testing this is generally not recommended for production deployments" [Configuring SPIRE](https://spiffe.io/docs/latest/deploying/configuring/) [vendor] | Use a managed Postgres or MySQL database |
| `skip_kubelet_verification = true`. A comment says Minikube cannot authenticate the kubelet certificate, "so skip validation" [agent config](https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/agent-configmap.yaml) [vendor] | The agent asks the kubelet which pod is calling. The plugin verifies the kubelet by default [k8s workload attestor](https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_agent_workloadattestor_k8s.md) [vendor] | Set it to `false` and supply the kubelet CA |
| `k8s_psat` node attestor, in the [server config](https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/server-configmap.yaml) [vendor] | This is real attestation. The server checks the agent's token with Kubernetes [k8s_psat](https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_server_nodeattestor_k8s_psat.md) [vendor] | Keep it. Rename `demo-cluster` and the trust domain |
| The workload entry matches the `default` service account [quickstart](https://spiffe.io/docs/latest/try/getting-started-k8s/#register-workloads) [vendor] | Pods that name no service account get `default` [Kubernetes service accounts](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/) [vendor], so they would share one identity | One service account per service |
| The sample client uses `hostPID`, `hostNetwork` and a `hostPath` volume [client manifest](https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/client-deployment.yaml) [vendor] | The CSI driver exists to avoid `hostPath` in workloads [SPIFFE CSI driver](https://github.com/spiffe/spiffe-csi) [vendor] | Mount the socket with the CSI driver |
| Server image 1.11.2 [server manifest](https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/server-statefulset.yaml) [vendor] | The latest release is 1.16.0 [SPIRE releases](https://github.com/spiffe/spire/releases) [vendor]. Only the current and previous minor series get security fixes [SPIRE security policy](https://raw.githubusercontent.com/spiffe/spire/main/SECURITY.md) [vendor] | Pin a supported version |

The project's Helm chart is a better start. Its docs call the plain install "suitable for non production environments" and give a separate production install with recommended settings turned on [Helm installation](https://spiffe.io/docs/latest/spire-helm-charts-hardened-about/installation/) [vendor]. Check it too: the agent chart's kubelet verification type also defaults to `skip` [agent chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/main/charts/spire/charts/spire-agent/values.yaml) [vendor], and the [recommendations page](https://spiffe.io/docs/latest/spire-helm-charts-hardened-about/recommendations/) [vendor] does not list that setting.

### Shortest safe path

The order and the checks are a [proposal]. The links support each mechanism.

| # | Do | Check before the next step |
|---|---|---|
| 1 | Pick one low-risk caller and one server. Give each its own service account. NIST asks for one identity per microservice [SP 800-204A, SM-DR18](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf) [independent] | The two pods show different service accounts, and neither is `default` |
| 2 | List every place the secret is stored and every caller that uses it. Write the rollback command and who may run it [proposal] | Server logs show no caller missing from the list |
| 3 | Install an issuer that attests before it issues [SP 800-204A, SM-DR16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf) [independent] | For SPIRE, every fix in the table above is in place |
| 4 | Issue both identities. Use the form `spiffe://<domain>/ns/<namespace>/sa/<account>`, which Istio requires [Istio and SPIRE](https://istio.io/latest/docs/ops/integrations/spire/) [vendor] | Each pod gets only its own ID. With SPIRE, an unregistered pod gets none |
| 5 | Turn on mTLS and still require the secret. Istio's permissive mode accepts mTLS and plaintext [mTLS migration](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor]. With go-spiffe, add an mTLS port beside the old one [proposal] | Metrics show `mutual_tls` and the expected source ID [verify mTLS](https://istio.io/latest/docs/ambient/usage/verify-mtls-enabled/) [vendor] for every call in the pair |
| 6 | In one change, require mTLS (`STRICT`) and allow only the caller's ID. Istio strongly recommends strict mode with identity rules [Istio security](https://istio.io/latest/docs/concepts/security/#dependency-on-mutual-tls) [vendor]. In Go, use `AuthorizeID` and close the old port [go-spiffe mTLS example](https://raw.githubusercontent.com/spiffe/go-spiffe/main/examples/spiffe-tls/README.md) [vendor] | The real caller still succeeds |
| 7 | Run the rejection tests below [proposal] | Both bad callers fail and the good caller succeeds |
| 8 | Practise rollback: return to permissive mode (or reopen the old port) and remove the rule, then go forward again [proposal] | The pair works on the old secret. Record how long it took |
| 9 | Stop sending and checking the secret. Wait at least one certificate lifetime and one redeploy of each service [proposal] | Identity without the secret succeeds. The secret without identity fails |
| 10 | Revoke the secret where it was issued, then delete every copy. Restarting a client does not revoke a credential [OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent] | The old value is refused everywhere it used to work |
| 11 | Repeat with the next pair. Keep the step 7 tests in CI [proposal] | When no plaintext caller is left, make strict mode and default deny apply to the whole namespace |

After step 10, rollback means issuing a new secret, not restoring the old one. [proposal]

### Rejection tests

| Caller | Istio result in the docs | SPIRE with go-spiffe |
|---|---|---|
| No identity | A client outside the mesh gets code `000` and curl exits with 56 [mTLS migration](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor] | The server config requires and verifies a client SVID [tlsconfig](https://pkg.go.dev/github.com/spiffe/go-spiffe/v2/spiffetls/tlsconfig) [vendor], so the handshake must fail |
| Valid identity, not authorized | A pod with another service account gets curl exit 56 at layer 4, or `RBAC: access denied` at layer 7 [ambient policy](https://istio.io/latest/docs/ambient/getting-started/enforce-auth-policies/) [vendor] | The server logs `unexpected ID` and ends the handshake [go-spiffe mTLS example](https://raw.githubusercontent.com/spiffe/go-spiffe/main/examples/spiffe-tls/README.md) [vendor] |

Until step 9 the server still checks the secret, so give both bad callers the valid secret. Otherwise a missing secret can cause the rejection and hide a broken identity check. Run the allowed caller in the same test, so that a stopped server does not look like a rejection. Confirm the reason in the server or proxy log. [proposal]

### What must not be skipped

- **Attestation.** Without it, any process that reaches the issuer can take an identity [inference]. NIST recommends authenticating the instance before issuing its certificate [SP 800-204A, SM-DR16](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf) [independent].
- **Authorization.** With mTLS alone, "anyone with a valid certificate can still access a service" [Istio best practices](https://istio.io/latest/docs/ops/best-practices/security/) [vendor]. NIST asks for service-to-service authorization as well as authentication [SP 800-207A](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf) [independent].
- **Rollback.** Overlap the old and new credential for a bounded period, then revoke the old one [OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent]. OWASP writes this about rotating secrets. Applying it here is an [inference].
- **Control of who can create pods.** In Kubernetes, the right to create a pod lets a user run as any service account in that namespace [RBAC good practices](https://kubernetes.io/docs/concepts/security/rbac-good-practices/#workload-creation) [vendor]. That user can therefore obtain any identity based on those accounts. [inference]

### What can wait, and until when

The triggers are a [proposal].

| Defer | Why it can wait | Adopt it when |
|---|---|---|
| Federation and nested SPIRE | Federation connects separate trust domains. Nesting suits multi-cloud setups [Scaling SPIRE](https://spiffe.io/docs/latest/planning/scaling_spire/#choosing-a-spire-deployment-topology) [vendor] | A second trust domain must call you, or you add a second cloud |
| SPIRE server replicas | One server is a single point of failure [Scaling SPIRE](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]. Agents renew at half of the lifetime by default [SPIRE agent reference](https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_agent.md#availability-target) [vendor], so one-hour SVIDs leave roughly 30 minutes to repair it. The Helm chart sets 4 hours [server chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml) [vendor], which leaves about 2 hours but lets a stolen SVID work longer [inference] | You cannot promise a repair within that window |
| CA rooted in a company PKI, or a key in a KMS | By default Istio signs its own root [plug in CA](https://istio.io/latest/docs/tasks/security/cert-management/plugin-ca-cert/) [vendor]. NIST recommends against a self-signed mesh CA [SP 800-204A, SM-DR12](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf) [independent], so record this as an accepted risk | You add a second cluster, handle regulated data, or already run a PKI |
| Per-route policy | An allow rule on the caller's ID works at layer 4 [ambient policy](https://istio.io/latest/docs/ambient/getting-started/enforce-auth-policies/) [vendor] | A caller should reach some routes and not others |
| Change board, audit pack, full secret inventory | Pull request review and Git history cover one team [proposal] | A second team edits policy, or an auditor or customer asks. Covered by the enterprise, compliance and discovery tickets |

### Common shortcuts and their risks

- **Staying in permissive mode.** For plaintext traffic it does no authentication or authorization checks by default [mTLS migration](https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/) [vendor]. Set an end date. [proposal]
- **Identity rules without strict mode.** A 2021 Istio advisory shows that a rule with `notNamespaces: ["foo"]` allows plaintext requests from `foo` [ISTIO-SECURITY-2021-004](https://istio.io/latest/news/security/istio-security-2021-004/) [vendor].
- **`AuthorizeAny` in Go.** It accepts any SPIFFE ID [tlsconfig](https://pkg.go.dev/github.com/spiffe/go-spiffe/v2/spiffetls/tlsconfig#AuthorizeAny) [vendor]. The unauthorized-caller test catches it. [inference]
- **A custom ID format.** One SPIRE adopter met Istio's fixed ID format and socket path. It turned mesh mTLS off while it changed the socket [Indeed engineering](https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/) [independent].
- **Enforcing everything on the first day.** One architect reports doing this and advises starting in log-only mode [deploy frequency account](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent].

### Development only: sources that do not attest

Nothing in this subsection belongs in a shared or production environment. [proposal]

- `spiffecli run` serves the Workload API on a laptop. The [README](https://raw.githubusercontent.com/defakto-security/spiffecli/main/README.md) [vendor] says it runs locally, and says nothing about attestation or production use. The [command docs](https://raw.githubusercontent.com/defakto-security/spiffecli/main/documentation/docs/run.md) [vendor] call it "a dev server that exposes a simulated Workload API".
- The [source code](https://raw.githubusercontent.com/defakto-security/spiffecli/main/internal/wlapi/workload.go) [vendor] returns the SPIFFE ID configured for each socket and does not check the caller. Any process that can open the socket gets that identity. [inference]
- Use it to write mTLS code and to run both rejection tests without a cluster. It cannot show that attestation or registration works. Use a separate trust domain name, and never add its CA to a shared trust bundle. [proposal]
- SPIRE on kind is the next step up, because it uses the real agent and server. The [CSI driver project](https://github.com/spiffe/spiffe-csi) [vendor] has a kind example.

## Aspiration vs evidence

**What sources show happened.** All of it is self-reported, and none is a controlled measurement:

- A platform team of about four, with about 40 microservices, had Linkerd in development within hours and on one production service three days later [Salt Security post](https://www.cncf.io/blog/2021/12/13/improving-platform-efficiency-reliability-and-performance-in-one-week-with-linkerd/) [independent]. The goal was load balancing, not removing secrets.
- A handful of cloud engineers with 50+ microservices installed Linkerd in under an hour and reached production in about a week. Certificate management took a few more weeks [finleap connect case study](https://www.cncf.io/case-studies/finleap-connect/) [vendor].
- A team with about 60 services planned six months for mTLS, SPIRE and policy, and took nine. It reports 34% fewer deploys, and admits its baseline was weak. It also reports credential incidents falling from 3.2 to 0.4 a month. The author does not name the company, so none of this can be checked [deploy frequency account](https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent) [independent].
- The two fast cases used Linkerd, not SPIFFE IDs or SPIRE. The third started with only a few long-lived API keys among other methods. I found no small team that published a move from static secrets to SPIFFE. The evidence is thin. [inference]

**What sources recommend, predict or market**:

- NIST's identity, attestation and authorization points are recommendations, not results [SP 800-204A](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf) [independent].
- A product marketer at an identity vendor says SPIRE needs at least one dedicated engineer and six months in simple environments [build or buy article](https://cloudsecurityalliance.org/articles/everyone-wants-spiffe-almost-no-one-can-afford-to-build-it-right) [vendor]. The article gives no measurement.
- "More secure" here means compared with a static key in a Kubernetes Secret, which anyone who can create a pod in the namespace can read [Kubernetes Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) [vendor]. That person could also run as the service's account, so this gap stays open. The expected gain is that a stolen SVID expires in hours. This is `unverified`. To test it, copy each credential out of a pod and record how long it works.

## Sources

- [vendor] https://istio.io/latest/docs/overview/dataplane-modes/: SPIFFE identity, ambient status (Istio 1.32 docs). Read: part
- [vendor] https://istio.io/latest/docs/concepts/security/: no code change, strict mode advice. Read: part
- [vendor] https://istio.io/latest/docs/ops/integrations/spire/: ID format, attestation difference. Read: part
- [vendor] https://istio.io/latest/docs/reference/commands/pilot-discovery/: 24-hour default. Read: part
- [vendor] https://istio.io/latest/docs/tasks/security/authentication/mtls-migration/: permissive to strict, no-identity test. Read: full
- [vendor] https://istio.io/latest/docs/ambient/usage/verify-mtls-enabled/: mTLS metrics. Read: part
- [vendor] https://istio.io/latest/docs/ambient/getting-started/enforce-auth-policies/: unauthorized-caller test. Read: part
- [vendor] https://istio.io/latest/docs/ops/best-practices/security/: mTLS is not authorization. Read: part
- [vendor] https://istio.io/latest/docs/tasks/security/cert-management/plugin-ca-cert/: self-signed default. Read: part
- [vendor] https://istio.io/latest/news/security/istio-security-2021-004/: plaintext bypass (2021). Read: full
- [vendor] https://linkerd.io/2/features/automatic-mtls/: Linkerd identity. Read: full
- [vendor] https://linkerd.io/2/reference/authorization-policy/: Linkerd identity names. Read: part
- [vendor] https://spiffe.io/docs/latest/try/getting-started-k8s/: quickstart. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/server-configmap.yaml: datastore, node attestor. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/agent-configmap.yaml: kubelet verification. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/server-statefulset.yaml: image 1.11.2. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire-tutorials/main/k8s/quickstart/client-deployment.yaml: host access. Read: full
- [vendor] https://spiffe.io/docs/latest/deploying/configuring/: SQLite advice. Read: part
- [vendor] https://spiffe.io/docs/latest/spire-about/spire-concepts/: attestation. Read: part
- [vendor] https://spiffe.io/docs/latest/spire-about/comparisons/: no authorization policy. Read: part
- [vendor] https://spiffe.io/docs/latest/planning/scaling_spire/: federation, nesting, single server. Read: full
- [vendor] https://spiffe.io/docs/latest/spire-helm-charts-hardened-about/installation/: Helm install types. Read: full
- [vendor] https://spiffe.io/docs/latest/spire-helm-charts-hardened-about/recommendations/: recommended settings. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml: chart 0.31.1 sets 4 hour X.509-SVIDs. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/helm-charts-hardened/main/charts/spire/charts/spire-agent/values.yaml: `skip` default. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_agent_workloadattestor_k8s.md: kubelet verification default. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/plugin_server_nodeattestor_k8s_psat.md: node attestation. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_server.md: SVID lifetime. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/doc/spire_agent.md: renewal at half-life. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/main/SECURITY.md: supported versions. Read: full
- [vendor] https://github.com/spiffe/spire/releases: 1.16.0 is latest (read 2026-12-13). Read: part
- [vendor] https://github.com/spiffe/spiffe-csi: avoiding `hostPath`. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/go-spiffe/main/examples/spiffe-tls/README.md: wrong-ID rejection. Read: full
- [vendor] https://pkg.go.dev/github.com/spiffe/go-spiffe/v2/spiffetls/tlsconfig: authorizers. Read: part
- [vendor] https://raw.githubusercontent.com/defakto-security/spiffecli/main/README.md: local Workload API. Read: full
- [vendor] https://raw.githubusercontent.com/defakto-security/spiffecli/main/documentation/docs/run.md: simulated API. Read: full
- [vendor] https://raw.githubusercontent.com/defakto-security/spiffecli/main/internal/wlapi/workload.go: no caller check. Read: full
- [vendor] https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/: `default` account. Read: part
- [vendor] https://kubernetes.io/docs/concepts/security/rbac-good-practices/: pod creation rights. Read: part
- [vendor] https://kubernetes.io/docs/concepts/configuration/secret/: Secret exposure. Read: part
- [vendor] https://www.cncf.io/case-studies/mezmo-client/: failed and successful mesh trials. Read: part
- [vendor] https://www.cncf.io/case-studies/finleap-connect/: small cloud team. Read: part
- [vendor] https://cloudsecurityalliance.org/articles/everyone-wants-spiffe-almost-no-one-can-afford-to-build-it-right: effort estimate. Read: part
- [independent] https://www.cncf.io/blog/2021/12/13/improving-platform-efficiency-reliability-and-performance-in-one-week-with-linkerd/: adopter-written account. Read: part
- [independent] https://engineering.indeedblog.com/blog/2024/07/workload-identity-with-spire-oidc-for-k8s-istio/: SPIRE with Istio. Read: full
- [independent] https://hackernoon.com/we-went-zero-trust-and-our-deploy-frequency-dropped-34percent: rollout cost. Read: full
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-204A.pdf: mesh identity recommendations (2020). Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf: service authorization (2023). Read: part
- [independent] https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html: overlap and revocation. Read: part

## Unknowns

- How long a small team needs to move its first pair from a static secret to SPIFFE. I found no published case.
- Whether `skip_kubelet_verification = false` works unchanged on kind or on each managed cluster.
- The exact error a go-spiffe server returns to a caller with no certificate. The docs show only the wrong-ID case, and I ran nothing.
- Databases and SaaS APIs that cannot check an SVID. Covered by the migration patterns ticket.
- The ticket does not define a small team. I read it as one team with one Kubernetes cluster and a few services.
- The ticket groups spiffecli with identity sources that do no attestation. Its README does not say so. That point rests on my reading of the source code on the main branch.
