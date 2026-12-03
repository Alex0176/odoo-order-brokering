from . import models
from . import wizard


def post_init_hook(env):
    """Translations are loaded after the data: copy the translated type names to the menu entries."""
    env["brokering.case.type"].with_context(active_test=False).search([])._sync_menu_name()
