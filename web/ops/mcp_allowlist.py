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

    # Seasons, projects and categories: lookups for filing parts
    'list_seasons',
    'list_projects',
    'list_categories',

    # Filing parts, since 2026-12-30: making and renaming projects, and moving parts between them.
    # All of it can be undone. Deleting a project is left to a person
    'create_project',
    'update_project',
    'move_parts',

    # The project page, since 2027-01-01: its description and links, and its build list. Since
    # 2027-01-02 all of the list, as people fix mistakes by telling Claude: also what is in the bins,
    # which has to be what the person said, orders, which are the person's, and undoing
    'get_project',
    'get_build_list',
    'get_build_line_history',
    'list_build_changes',
    'undo_build_change',
    'set_need',
    'add_bought_items',
    'update_bought_item',
    'delete_bought_item',
    'search_bought_items',
    'list_stores',
    'put_in_bin',
    'record_lab_check',
    'count_bin',
    'count_good_prints',
    'keep_older_parts',
    'start_order',
    'take_over_order',
    'take_off_order',
    'place_order',
    'record_order',
    'correct_order',
    'receive_order',
    'stop_waiting_for_items',

    # A project's documents, which fpro.team keeps, since 2027-01-01. AI gets an address to send a
    # file to; every version is kept. It may remove one too, as that can be undone. Not
    # use_document_version: a person looks at both versions first
    'list_documents',
    'start_document_upload',
    'rename_document',
    'remove_document',
    'put_back_document',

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

    # Sending parts to Onshape, since 2026-12-27. Uploading and updating are refused without the
    # number of calls a person has agreed to (web/ops/onshape_export.py). The rest are free
    'browse_onshape',
    'get_onshape_document',
    'get_onshape_allowance',
    'check_onshape_upload',
    'upload_part_to_onshape',
    'check_onshape_update',
    'update_onshape_part',

    # Adding one document to the saved copy by its link, since 2026-12-30. Refused, like the two
    # above, without the calls a person has agreed to
    'add_onshape_document',

    # 3D printed parts: looking at them since 2026-12-30, and since 2026-12-31 getting and updating
    # their models. Loading, checking and getting are refused, like the ones above, without the calls
    # a person has agreed to. A person still makes the print file and sends it
    'list_printed_parts',
    'get_printed_part',
    'load_onshape_document',
    'list_prints_of_onshape_tab',
    'add_printed_parts',
    'check_printed_parts',

    # Uploading an STL or STEP file to print, since 2027-01-01. It gives a short-lived address for one
    # part's file (web/services/model_upload.py), as a file can't be sent in a tool call
    'start_model_upload',

    # 3D printers, since 2026-12-30: only to look, so that Claude can help when one is in trouble
    # (guides/fixing-printers.md). Neither gives a printer's access code
    'list_printer_status',
    'list_print_runs',

    # Deliberately not listed:
    #   send_print, cancel_print            a person has to look at the bed
    #   list_printers, update_printer, ...  a printer's access code is its only protection
    #   start_print_helper_setup            sets up computers that are given those codes
    #   unlink_onshape_part                 leads to a second copy of the part in Onshape
    #   read/import_onshape_part,
    #   load_onshape_pictures               spend Onshape calls to look around
    #   add_printed_part,
    #   refresh_printed_part                add_printed_parts does both, and finds renumbered parts
    #   add_printed_file,
    #   replace_printed_file                what the address from start_model_upload runs
    #   generate_gcode, download_gcode,
    #   download_part                       undecided, see plans/mcp-access.md
    #   create_season, set_current_season,
    #   rename_category                     shop-wide, affect every part
    #   delete_project                      destructive
    #   delete_material, delete_tool        destructive
    #   update_machine/general_settings     shop-wide settings
})
