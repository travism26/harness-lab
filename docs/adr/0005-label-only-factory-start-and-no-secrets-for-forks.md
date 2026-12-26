# The factory starts from a ready Spec, and fork PRs get no secrets

The repo is public and the factory holds secrets. Opening an issue starts nothing. Fork pull requests never get secrets. A Ticket starts when the factory App adds `factory:start`, and the App adds it only for a hand Ticket the owner approved with `owner:implement` or for a child of a Spec that wears `builder:spec-ready`. The claim comment names that ready or approval event. The owner no longer adds `owner:implement` to a Spec: the owner reviews the draft pull request. Outside users cannot add `builder:spec-ready` or `owner:implement`. The picker still runs Implement only from the App's `factory:start`.

This makes the factory slower to start than reacting to every issue, but anyone can open an issue or a pull request on a public repo and none of them should be able to spend credit or reach credentials.
