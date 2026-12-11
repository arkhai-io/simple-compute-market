"""The registry's HTTP binding: its routes, admission, and the filter grammar.

The aggregate router is ``core_registry.api.routes.router``. It is not re-exported
here: the routes import the registry's service modules, which import this
package's filter grammar, so a package import of the routes would make importing
a service module first circular.
"""
