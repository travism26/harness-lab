# Design for a fair before/after comparison of static secrets and SPIFFE identity on Kubernetes

## Question

In a Kubernetes lab with two deployments of the same service, one using static secrets and one with no secrets using SPIRE on kind, what should be measured to compare them fairly, and how?

This is a design. Nothing has been built or run, and every expected result is a prediction.

## Findings

### Short answer

- Compare three arms, not two: a common static-secret setup, a well run static-secret setup, and SPIRE. The headline result is SPIRE against the well run one. [proposal]
- Expect SPIRE to win on the number of static secrets and on exposure after an unnoticed theft. Expect no SPIRE win on which calls one stolen caller credential allows. Expect SPIRE to lose on overhead, issuer outages and revocation by deleting a registration entry. [inference]

### Facts the design rests on

- **Secret in an environment variable.** Kubernetes says "a Secret update will not be seen by the container unless it is restarted" [Kubernetes task page](https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/#define-container-environment-variables-using-secret-data) [vendor].
- **Secret as a mounted file.** The file updates without a restart. The delay can be as long as the kubelet sync period plus cache propagation delay, and a `subPath` mount never updates [Kubernetes Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) [vendor]. The sync period defaults to 1 minute [kubelet configuration](https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/) [vendor].
- **The application must reload the file.** A new file does not change a credential already held in memory [OWASP Secrets Management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent].
- **SVID lifetime has two defaults.** The SPIRE 1.16.0 server defaults to 1 hour for X.509-SVIDs and 5 minutes for JWT-SVIDs [SPIRE server reference](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_server.md) [vendor]. The SPIRE Helm chart 0.31.1 sets 4 hours and 1 hour instead [chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml) [vendor].
- **Rotation point.** Without `availability_target`, the agent renews an X.509-SVID at about half its lifetime, with jitter of 10% of that half [SPIRE rotation code](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/common/rotationutil/rotationutil.go) [vendor]. The agent checks on its sync with the server, every 5 seconds by default [SPIRE agent reference](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_agent.md) [vendor]. Each check draws new jitter, so expect renewal at 27 to 30 minutes for a 1 hour SVID. [inference]
- **Deleting a registration entry stops renewal but does not cancel an issued SVID.** The agent drops the entry and its cached SVID [SPIRE agent cache](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/agent/manager/cache/lru_cache.go) [vendor], then answers the workload with `no identity issued` [Workload API handler](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/agent/endpoints/workload/handler.go) [vendor]. The go-spiffe `X509Source` replaces its SVID only when a new one arrives [go-spiffe 2.10.0](https://raw.githubusercontent.com/spiffe/go-spiffe/v2.10.0/workloadapi/x509source.go) [vendor].
- **What that means for revocation.** The workload, or a thief with a copy, can open new connections until the SVID expires, unless the receiver refuses the SPIFFE ID. For the workload's current SVID that is roughly 30 to 60 minutes after deletion at a 1 hour lifetime, and 2 to 4 hours at 4 hours. [inference] The SPIRE proposal for forced rotation put "Leaf SVID revocation" out of scope and chose to rotate the signing authority [SPIRE issue 1934](https://github.com/spiffe/spire/issues/1934) [vendor].
- **Open connections outlive both.** NIST says mTLS authentication happens at connection setup and "is not performed again in subsequent calls", so it limits connection length to the certificate lifetime or as little as 15 to 30 minutes [NIST SP 800-207A](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf) [independent]. An API key can be checked on each request, which can favor the static arms. [inference]

### Lab shape and the three arms

One small image with an authentication switch runs as three callers and two receivers. Four of the six caller-receiver pairs are allowed, so one caller may use both receivers. Everything except authentication is the same in every arm. [proposal]

| Arm | Identity and credentials | Basis |
|---|---|---|
| `A-basic` | One API key shared by all callers, in a Kubernetes Secret, read as an environment variable. No encryption at rest. | Services often share secrets, according to [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent]. Secrets are unencrypted in etcd by default [Kubernetes good practices](https://kubernetes.io/docs/concepts/security/secrets-good-practices/) [vendor]. |
| `A-tuned` | One key per allowed pair, mounted as a file that the application reloads. Encryption at rest, narrow RBAC, one namespace per service, scripted rotation with an overlap period. | Encryption, least privilege and separate namespaces: [Kubernetes good practices](https://kubernetes.io/docs/concepts/security/secrets-good-practices/) [vendor]. Files over environment variables: [OWASP Kubernetes](https://cheatsheetseries.owasp.org/cheatsheets/Kubernetes_Security_Cheat_Sheet.html) [independent]. Two live credentials during rotation: [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) [independent]. |
| `B` | No application secret. X.509-SVID mTLS through go-spiffe, with an allow-list of SPIFFE IDs at each receiver. | The Workload API needs no credential from the caller, according to [SPIFFE concepts](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/) [vendor]. |

- **Transport.** Both A arms use TLS, because a plaintext API key would be a straw man. Their two receiver TLS keys are static secrets too. [proposal]
- **Cluster.** Use one kind cluster per arm, with one control plane, two workers and a node image pinned by digest. kind supports both [kind configuration](https://kind.sigs.k8s.io/docs/user/configuration/) [vendor]. Turn on API audit logs in every arm.
- **SPIRE.** Install the pinned Helm chart. Its CSI driver mounts the Workload API socket into pods, which then need no `hostPath` volume [SPIFFE CSI driver](https://github.com/spiffe/spiffe-csi) [vendor]. Set the X.509-SVID lifetime to 1 hour, and repeat revocation at the chart's 4 hours. [proposal]
- **Registration.** Use one `ClusterSPIFFEID` per service, which selects pods by label and namespace [ClusterSPIFFEID reference](https://raw.githubusercontent.com/spiffe/spire-controller-manager/main/docs/clusterspiffeid-crd.md) [vendor]. Turn off the chart's default one. It is a fallback for unmatched pods [chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml) [vendor]. With it on, a pod whose own registration is deleted can still get an identity, which voids the revocation test. [inference]
- **Two optional controls.** Static client certificates with mTLS separate the cost of mTLS from the cost of SPIRE. Projected service account tokens test a built-in alternative. [proposal] They last 1 hour by default, the kubelet refreshes them, and deleting the pod expires them [Kubernetes service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/) [vendor]. If that control matches `B`, the gain comes from short-lived identity, not from SPIFFE. [inference]

### Measurement table

Sample counts are starting points. Uncited cells are [proposal].

| Measure and definition | Baseline | Method and sample | Fairness notes | Limits, and what else it could measure |
|---|---|---|---|---|
| **1. Static secret count.** Values that a person or script must create, store and rotate. | By design, `A-basic` has 1 key and 2 TLS keys. `A-tuned` has 4 and 2. | List Secrets, volumes and key files, minus the same list from an empty cluster. One count per arm, on 3 fresh clusters. [proposal] | `B` should show 0. Report SPIRE's own keys beside it: the chart keeps the server's signing keys on disk [chart values](https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml) [vendor]. | Depends on the number of pairs, so give the formula. Measures inventory, not risk. |
| **2. Copies.** Places where one value can be read. | Both A arms. | Plant a marked test key. Search etcd, manifests, pod environment, files, process memory and logs. One sample is one place. [proposal] | Search `B` for SVID private keys in the same places. | A minimum: CI systems, laptops and backups are not searched. |
| **3. Onboarding and distribution.** Human steps and time from adding a fourth caller to its first accepted call. | `A-tuned` runbook. | Count commands, file edits and approvals in one runbook, checked by 3 clean runs. Scripted time over 10 runs. Human time over 5 runs per arm, alternating arms. [proposal] | Same counting rule for both. Report controller actions and the one-time SPIRE installation apart. | A wrapper script can turn ten steps into one, so publish the list. The operator learns during the test. Load images first, or time measures image pulls. |
| **4. Planned rotation.** Time until every caller uses the new credential and the old one is refused. Also restarts and failed calls. | `A-basic` with a rolling restart. `A-tuned` with file reload. | 30 rotations per A arm at random offsets. For `B`, 5 workloads over 6 renewals, about 3 hours. Steady calls throughout. [proposal] | For `B`, record renewal and the old SVID's expiry apart. Expect 0 restarts in `A-tuned` and `B`. | `A-tuned` may mostly measure kubelet sync. A pod annotation change triggers an immediate refresh for a ConfigMap [Kubernetes ConfigMap task](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/) [vendor]. |
| **5. Emergency revocation.** Time from the order until a stolen credential is refused on a new connection. | `A-tuned`: remove the key at the receiver. | Replay a copy once per second. 30 trials per arm for refusal at the receiver, 10 for entry deletion. [proposal] | Both receiver lists are mounted files, so expect a tie. Report entry deletion apart, where `B` should lose. Repeat with one connection held open. | A timeout or crash can look like a refusal. Count only an authentication error while another caller succeeds. |
| **6. Blast radius.** Accepted caller-receiver pairs, and how long the copy works. | `A-basic` should allow 6 pairs, `A-tuned` 1. | Steal one credential from each caller. Try all 6 pairs from another namespace and from outside the cluster. Repeat for a receiver, a node and the control plane. 3 repeats. [proposal] | Until it expires, an SVID allows every pair its caller has: 1, or 2 for the caller with both receivers. Also run `A-tuned` with 1 hour rotation, to separate short life from SPIFFE. | Measures the policy that was configured, not the chance of theft. |
| **7. Misuse detection.** Time from replay to an alert that names the stolen identity. | `A-tuned` with key IDs in the receiver log. | 20 replays per arm among normal calls, with one alert rule for both. Count false alerts. [proposal] | API audit records start in `kube-apiserver` [Kubernetes auditing](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/) [vendor], so they cannot show a file read inside a pod. [inference] | Measures the rule and the log delay, not detection of an unknown attacker. |
| **8. Overhead.** CPU, memory, pods and objects added by SPIRE. | `A-tuned` cluster, same load. | 5 fresh clusters per arm, 10 minutes of warm-up, 30 of sampling. One sample is one cluster's mean. [proposal] | `B` should lose. Report server, agent per node and controller apart. | A fixed cost looks large on 5 workloads. SPIRE's docs say server load grows with registration entries [SPIRE scaling](https://spiffe.io/docs/latest/planning/scaling_spire/) [vendor]. |
| **9. Request cost.** Added latency and CPU per call. | `A-tuned` over TLS. | 5 runs of 5 minutes per arm at a fixed rate, in alternating order. One sample is one run, not one request. [proposal] | Report new and reused connections apart. Use the static mTLS control to isolate SPIRE. | On one host this may measure CPU contention. No real network delay. |
| **10. Issuer outage.** Time until calls fail after the credential system stops. | `A-tuned` with the API server stopped. | Stop the SPIRE server at random points, 10 trials. [proposal] | `B` should lose: a static key keeps working. | Depends on the SVID lifetime and on running one SPIRE server. |

### Rules for a fair result

- Write down every expected result before the first run. [proposal]
- Before each trial, check that an allowed call succeeds and a wrong credential is refused. [proposal]
- Take every timestamp inside the cluster. Docker Desktop runs in a Linux VM [kind known issues](https://kind.sigs.k8s.io/docs/user/known-issues/) [vendor], so host and cluster clocks may differ. [inference]
- Give the median, minimum, maximum and every raw value. Do not report a 95th percentile from 30 trials: there is a 21% chance that all 30 fall below the true one. [inference]
- Test pod creation in both arms. A user who can create a pod that uses a Secret can see its value [Kubernetes good practices](https://kubernetes.io/docs/concepts/security/secrets-good-practices/) [vendor]. SPIRE identifies pods by namespace, service account and labels [SPIRE workload attestor](https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/plugin_agent_workloadattestor_k8s.md) [vendor]. The same user may therefore get the SVID. [inference]
- Include the worst case for `B`. SPIRE's self-assessment says a compromised server database can let an attacker register workloads or publish keys in the trust bundle [SPIFFE/SPIRE self-assessment](https://raw.githubusercontent.com/cncf/tag-security/main/community/assessments/projects/spiffe-spire/self-assessment.md) [vendor].

### What a lab can show, and what needs production data

| Question | Lab | Production data needed |
|---|---|---|
| Does rotation need a restart, and how long does each mechanism take? | Yes, directly. [proposal] | Change windows and approvals. |
| Which calls does one stolen credential allow? | Yes, for the configured policy. [proposal] | How broad real keys are, and how often they leak. |
| Is SPIFFE faster to onboard? | Step counts and scripted time only. [proposal] | Median time across many teams. |
| Is it cheaper? | Resource use on a small cluster. [proposal] | Staff time, on-call load and scale. |
| Is misuse found sooner? | Only whether logs name the caller. [proposal] | Real incidents. |

### Recording results for a rerun

- Keep one folder per run with the arm, host size, image digests, chart and SPIRE versions, rendered manifests and both SVID lifetimes. [proposal]
- Write raw events as JSON lines: trial ID, arm, event, timestamp and result. Log key IDs and certificate serials, never keys or tokens. [proposal]
- Give each measure one command, and build the result table from raw files only. Keep failed trials with the reason. Compare only runs from the same host and versions. [proposal]

### Two decisions for the owner

- **A separate Goal for the lab?** Recommendation: yes, after the synthesis. It has its own outcome and needs about four tickets. Run rows 1, 3, 4, 5, 6 and 8 first. The owner decides. [proposal]
- **X.509-SVID only, or JWT-SVID too?** Recommendation: X.509-SVID only in the first round. SPIFFE advises X.509-SVIDs whenever possible because a token can be replayed, and names a layer 7 proxy as a case for JWT [SPIFFE concepts](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/) [vendor]. Add a JWT-SVID arm later, on rows 5, 6 and 9, if the roadmap includes such a proxy. It is a bearer token [JWT-SVID specification](https://spiffe.io/docs/latest/spiffe-specs/jwt-svid/) [vendor], so it is the closer match to an API key. The owner decides. [proposal]

## Aspiration vs evidence

What sources show happened:

- Measured, in one study: with no service mesh, mTLS raised 99th percentile latency by up to 3% and client CPU and memory by up to 100%, against the same Kubernetes service without mTLS. The test server added a 200 ms delay to each response [mTLS service mesh report](https://arxiv.org/html/2411.02267v1) [independent]. That delay makes the handshake look cheaper in percent. [inference]
- The evidence is thin. No source read here measured static secrets against SPIFFE, and the SPIRE renewal and deletion behavior above was read from code, not observed. [inference]

What sources recommend, predict or market:

- SPIFFE's docs say that short-lived, automatically rotated keys minimize exposure from a leak [SPIFFE concepts](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/) [vendor]. A security gain over `A-tuned` is `unverified`. Rows 5 and 6 test it.
- NIST recommends a short-lived, verifiable identity credential for each service [NIST SP 800-207A](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf) [independent].
- Faster onboarding than `A-tuned` is `unverified`, and row 3 tests it. Lower total cost than `A-tuned` is `unverified`, and a lab cannot settle it. [inference]

## Sources

- [vendor] https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/: environment variables and restarts. Read: part
- [vendor] https://kubernetes.io/docs/concepts/configuration/secret/: how a mounted Secret updates. Read: part
- [vendor] https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/: kubelet defaults. Read: part
- [vendor] https://kubernetes.io/docs/concepts/security/secrets-good-practices/: baseline controls. Read: full
- [vendor] https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/: refresh on annotation change. Read: part
- [vendor] https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/: projected token lifetime. Read: part
- [vendor] https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/: where audit records start. Read: part
- [vendor] https://kind.sigs.k8s.io/docs/user/configuration/: node count and images. Read: part
- [vendor] https://kind.sigs.k8s.io/docs/user/known-issues/: Docker Desktop VM. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_server.md: server defaults. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/spire_agent.md: sync interval. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/common/rotationutil/rotationutil.go: renewal point and jitter. Read: full
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/agent/manager/cache/lru_cache.go: entry removal. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/pkg/agent/endpoints/workload/handler.go: response with no identity. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire/v1.16.0/doc/plugin_agent_workloadattestor_k8s.md: Kubernetes selectors. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/go-spiffe/v2.10.0/workloadapi/x509source.go: SVID replacement. Read: part
- [vendor] https://github.com/spiffe/spire/issues/1934: revocation scope. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/helm-charts-hardened/spire-0.31.1/charts/spire/charts/spire-server/values.yaml: lifetimes, key storage, default identity. Read: part
- [vendor] https://raw.githubusercontent.com/spiffe/spire-controller-manager/main/docs/clusterspiffeid-crd.md: registration, main branch on 2026-12-13. Read: full
- [vendor] https://github.com/spiffe/spiffe-csi: socket injection without `hostPath`. Read: part
- [vendor] https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/: Workload API, rotation, JWT advice. Read: part
- [vendor] https://spiffe.io/docs/latest/spiffe-specs/jwt-svid/: bearer token. Read: part
- [vendor] https://spiffe.io/docs/latest/planning/scaling_spire/: server load. Read: part
- [vendor] https://raw.githubusercontent.com/cncf/tag-security/main/community/assessments/projects/spiffe-spire/self-assessment.md: server database compromise. Read: part
- [independent] https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html: sharing, reload, rotation. Read: part
- [independent] https://cheatsheetseries.owasp.org/cheatsheets/Kubernetes_Security_Cheat_Sheet.html: mounted volumes. Read: part
- [independent] https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207A.pdf: connection-level authentication. Read: part
- [independent] https://arxiv.org/html/2411.02267v1: mTLS overhead, 2024, one author at Red Hat. Read: part

## Unknowns

- No SPIRE document was found that states in words what happens to an issued SVID after its entry is deleted. The answer here comes from code. Test it first: rows 5 and 6 depend on it.
- Not established: how long kubelet propagation takes on kind, and whether the annotation refresh documented for ConfigMaps also works for Secrets.
- The trial counts are judgment until a pilot shows the spread.
- A vault-backed static arm is left out. It would be a stronger baseline where a vault exists.
- The ticket asks for two deployments. This doc splits deployment A into an environment variable variant and a mounted file variant, because one cannot be both the common case and good practice.
