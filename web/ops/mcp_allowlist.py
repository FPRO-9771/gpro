"""The MCP allow list: the one place that says what AI may do.

An op is available over MCP only if its name is in this set. Anything not
listed is denied: it is left out of the MCP tool list and refused if called.
New ops are therefore denied until someone adds them here, and the diff of
this file is the full record of what AI gained or lost.

The web UI is not affected by this list.
"""

MCP_ALLOWED_OPS = frozenset({
    # The team's guides and shop standards, which anyone can read at /guides
    'list_guides',
    'read_guide',

    # Library and machine lookups, needed to design anything
    'list_materials',
    'get_material',
    'list_tools',
    'get_cutting_params',
    'get_machine_settings',
    'get_general_settings',

    # The shared library: materials, tools and their cutting parameters.
    # Allowed since 2026-12-14: AI may do here what anyone can do on the
    # Settings pages, except delete
    'create_material',
    'update_material',
    'create_tool',
    'update_tool',
    'get_cutting_params_table',
    'update_cutting_params',

    # Seasons and categories: lookups for filing parts
    'list_seasons',
    'list_categories',

    # Parts and jobs: read, review, create and edit
    'list_parts',
    'get_part',
    'create_part',
    'update_part',
    'duplicate_part',
    'set_tube_side',
    'cut_off_tube',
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

    # Deleting, since 2026-12-26, for when AI has made a mistake. A part goes to a list a person can
    # restore it from, and its name has to be sent with its id
    'delete_part',
    'delete_job',
    'list_deleted_parts',
    'restore_part',

    # The list of users, for a connection signed in as a mentor: these ops are
    # mentor_only, so the funnel refuses them to anyone else
    'list_users',
    'create_user',
    'update_user',

    # Deliberately not listed:
    #   upload_part_to_onshape,
    #   update_onshape_part                 a person looks first, and they spend Onshape calls
    #   generate_gcode, download_gcode,
    #   download_part                       undecided, see plans/mcp-access.md
    #   create_season, set_current_season,
    #   rename_category                     shop-wide, affect every part
    #   delete_material, delete_tool        destructive
    #   update_machine/general_settings     shop-wide settings
    #   delete_user                         destructive
    #   set_user_password, change_password  a password typed into a chat stays in its history
})
