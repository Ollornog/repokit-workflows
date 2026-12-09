# The grype version of the weekly rebuild check (auto-merge.yml, job rebuild-check reads this line at the pinned commit).
# Not built: a Dockerfile only so that Dependabot (docker) raises the pin.
FROM anchore/grype:v0.122.1@sha256:661583704a253c0448ed63998b5ea2cd9d5a76ee71eedc4aed439b8ce3e93a1c
