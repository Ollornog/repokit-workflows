# The Renovate version of the reusable workflow renovate.yml (the job reads this line at the pinned commit).
# Not built: a Dockerfile only so that Dependabot (docker) raises the pin in ONE place for every calling repository.
FROM renovate/renovate:45.15.3@sha256:f4c70585410bf5dde200c00985dd518991257dad21d55e455e071269a0fbe726
