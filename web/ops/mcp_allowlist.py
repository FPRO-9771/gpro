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

    # Seasons and categories: lookups for filing parts
    'list_seasons',
    'list_categories',

    # Parts and jobs: read, review, create and edit
    'list_parts',
    'get_part',
    'create_part',
    'update_part',
    'duplicate_part',
    'get_job',
    'create_job',
    'update_job',
    'save_part_jobs',
    'move_job',
    'reorder_jobs',
    'preview_job',
    'validate_job',
    'preview_part',
    'validate_part',

    # Deliberately not listed:
    #   delete_part, delete_job             destructive
    #   generate_gcode, download_gcode,
    #   download_part                       undecided, see plans/mcp-access.md
    #   create_season, set_current_season,
    #   rename_category                     shop-wide, affect every part
    #   create/update/delete material/tool  shared library affects every part
    #   update_cutting_params               shared library affects every part
    #   get_cutting_params_table            undecided; get_cutting_params covers one pair
    #   update_machine/general_settings     shop-wide settings
})
