# The grype version of the weekly rebuild check (auto-merge.yml, job rebuild-check reads this line at the pinned commit).
# Not built: a Dockerfile only so that Dependabot (docker) raises the pin.
FROM anchore/grype:v0.124.0@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77
