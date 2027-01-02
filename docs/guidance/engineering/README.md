---
tags: [engineering]
---

# Engineering guidance

Guidance that holds in a repository using neither the change workflow nor OpenSpec:
how tests are placed and written, how comments and documents describe the system,
how code is composed, configured, packaged, and deployed. Each file states its rules
with neutral examples; a repository applying a rule states its own instance in its
own documents and cites the file here. These files link only to each other, so the
layer reads whole without anything above it.

## How the files are organized

The files sit flat in this directory, each named by its subject. A rule that has a
neutral principle and a form particular to one language or tool is two files: the
principle in the file named by its subject, and the form in a file named by the
subject and the tool, such as `testing.md` and `testing-python.md`, so a repository
in another language reads the principle without the form. The directory is
organization for people navigating the tree and carries no meaning: a file's
frontmatter alone states its layer and its tags. Directories may nest once the files
grow too many to navigate, named for their organization rather than after the tags
of the files within.

## Tags

Every file carries YAML frontmatter whose `tags` hold `engineering` and only tags
from this table. A file's tags name what it covers, and content on another subject
goes in another file. A `topic` tag names a subject of the work;
a `tool` tag names a tool a developer, a build, or a deployment runs, and a library
the code imports carries its language's tag.

| Tag | Kind | Description |
|---|---|---|
| `engineering` | layer | Holds in a repository that uses neither the change workflow nor OpenSpec |
| `documentation` | topic | Permanent documents: the kind of material each holds, current state, provenance, citations and relative links, maintaining written rules |
| `comments` | topic | Comments and docstrings: what they say and what they never say |
| `diagrams` | topic | Diagrams, their sources and exports, what holds them to what they draw, and what they draw and label |
| `dependencies` | topic | Imports and declared dependencies, and where a package belongs |
| `testing` | topic | Test levels, the coverage between them, seams, doubles, and determinism |
| `implementation` | topic | How production code is written: guards, libraries, composition and class hierarchies, reaching external programs, service layering, separating creation from use, operations safe to repeat, the time a process reads, operator controls |
| `adversarial-design` | topic | Systems whose components answer to parties that do not trust one another: authority over a decision, claim admissibility, clocks, order and deadlines between parties, evidence, dispute adjudication, and enforcement |
| `generated-code` | topic | Code a generator writes: what is written and what is generated from it, when it is reused, where a generator runs, and what may depend on one |
| `repository-content` | topic | What may enter a repository, private or public |
| `terms` | topic | Vocabulary: one name per concept, one home per term |
| `persistence` | topic | Stored representations, schema changes, migrations, and cutovers |
| `eventing` | topic | A service's events: one eventing system, recording with the state change, delivery guarantees, and the envelope and its evolution |
| `messaging` | topic | Messages between services: signing in both directions, trust in configured keys, the signature format and what it covers, the fields a message carries, and storing a message holding a secret or kept as evidence |
| `configuration` | topic | How a service resolves its configuration and secrets, and the documents it is given |
| `packaging` | topic | Builds, artifacts, locks, environments, and images |
| `deployment` | topic | How a service is deployed and started: dependencies, startup refusals, the check before deploying, rehearsal |
| `versioning` | topic | Version numbers, compatibility commitments, versioned contracts, and retiring compatibility |
| `releasing` | topic | How built artifacts become a release: where they are stored, how a build is described, loaded and promoted, where what runs is recorded, how their qualification is recorded, and how the release is described to its users |
| `operational-commands` | topic | Commands, build targets, and scripts an operator, a job, or a deployment runs to change a system's state outside its routine work: how they guard their effects and how they are accepted |
| `cross-repository` | topic | What one repository offers others, and how it takes in another's artifacts |
| `python` | tool | The Python language and the libraries Python code imports |
| `uv` | tool | The uv package and project manager |
| `hatchling` | tool | The Hatchling build backend |
| `docker` | tool | Dockerfiles and image builds |
| `kubernetes` | tool | Kubernetes workloads, ConfigMaps, Secrets, and probes |
| `helm` | tool | Helm charts, values, and render tests |
| `ansible` | tool | Ansible playbooks and roles |
