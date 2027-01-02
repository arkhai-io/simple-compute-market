"""The registry's HTTP binding: its handlers, admission, and the filter grammar.

No handler module is imported here: the handlers import the registry's service modules,
which import this package's filter grammar, so a package import of the handlers would
make importing a service module first circular.
"""
