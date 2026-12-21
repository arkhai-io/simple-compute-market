"""A storefront connection's local lifecycle, knowing no mechanism.

The installation of a connection's credentials into the storefront's own secret
overlay, its per-operation backup and guarded rollback, the judgement of manual
values over the configuration the storefront will read, the inputs checked before
anything starts, and the write-ahead state record from which an interrupted
operation resumes, with the client key and device code kept beside it; and the
readiness checks, run through a port each CLI fills, with the registry write-key
check over the registry client and the endpoint check over a health reading the
CLI supplies. The connection service's wire and the commands
that drive it are not here: each seller CLI composes them over these modules.
"""
