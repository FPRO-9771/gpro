"""The MCP allow list: the one place that says what AI may do.

An op is available over MCP only if its name is in this set. Anything not
listed is denied: it is left out of the MCP tool list and refused if called.
New ops are therefore denied until someone adds them here, and the diff of
this file is the full record of what AI gained or lost.

The web UI is not affected by this list.
"""

MCP_ALLOWED_OPS = frozenset({
    # Library and machine lookups, needed to design anything
    'list_materials',
    'get_material',
    'list_tools',
    'get_cutting_params',
    'get_machine_settings',
    'get_general_settings',

    # Projects: read, review, create and edit
    'list_projects',
    'get_project',
    'preview_project',
    'preview_projects',
    'validate_project',
    'create_project',
    'update_project',
    'duplicate_project',

    # Deliberately not listed:
    #   delete_project                      destructive
    #   generate_gcode, download_gcode      undecided, see plans/mcp-access.md
    #   create/update/delete material/tool  shared library affects every project
    #   update_cutting_params               shared library affects every project
    #   get_cutting_params_table            undecided; get_cutting_params covers one pair
    #   update_machine/general_settings     shop-wide settings
})
