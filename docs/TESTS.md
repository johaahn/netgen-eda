# List of tests

Total: 210 tests

## tests.test_board.TestAgent
- `test_apply_patch_places_and_logs`
- `test_apply_patch_rejects_unknown_op`
- `test_extract_patch_from_markdown`
- `test_run_stage_with_fake_llm_fixes_violation`
- `test_vision_check_renders_and_calls`
- `test_vision_check_requires_vision_llm`

## tests.test_board.TestArbitraryRotation
- `test_bbox_arbitrary_angle`
- `test_drc_arbitrary_rotation_no_false_overlap`
- `test_obb_overlap_and_clearance`
- `test_pad_positions_arbitrary_angle`
- `test_polygon_centroid`

## tests.test_board.TestAutoPlanes
- `test_auto_planes_from_schematic`

## tests.test_board.TestConnectivity
- `test_connected_net_passes`
- `test_expected_nets_unrouted`
- `test_rotation_moves_pads`
- `test_unconnected_pad_detected`
- `test_via_connects_both_layers`

## tests.test_board.TestDiffPair
- `test_diff_pair_declaration_routing_and_drc`
- `test_route_all_handles_diff_pairs`
- `test_route_all_length_matches_groups_and_impedance_sets_width`

## tests.test_board.TestEdgeConnectorAndStats
- `test_outline_point_at_square`
- `test_placement_stats_ring`
- `test_preplace_edge_rectangle`
- `test_preplace_edge_ring`

## tests.test_board.TestExoticExtensions
- `test_arc_outline_drc_and_gerber`
- `test_cutout_drc_and_undo`
- `test_cutout_in_edge_cuts`
- `test_ipc2581_export`
- `test_npth_flashed_in_edge_cuts`
- `test_router_avoids_cutout`

## tests.test_board.TestFabPackage
- `test_fab_package_files`
- `test_pnp_csv`

## tests.test_board.TestFootprintDSL
- `test_builder_chainable_and_dict`
- `test_place_accepts_footprint_object`
- `test_rect_pad_in_gerber`

## tests.test_board.TestGeometricDRC
- `test_clean_placement_has_no_violation`
- `test_clearance_depends_on_ipc_class`
- `test_component_outside_board`
- `test_keep_out`
- `test_net_clearance_same_layer_only`
- `test_overlap_detected`
- `test_record_violations_roundtrip`
- `test_rotation_swaps_footprint`
- `test_trace_width_violation`
- `test_unknown_ipc_class_raises`
- `test_via_drill_and_pad`
- `test_waiver_suppresses_violation`

## tests.test_board.TestGerber
- `test_bottom_layer_and_via_exported`
- `test_check_refuses_dirty_board`
- `test_export_is_deterministic`
- `test_golden_files_match`

## tests.test_board.TestGridFromComponentGcd
- `test_grid_is_gcd_of_pad_offsets_and_divisor_override`

## tests.test_board.TestHistory
- `test_place_undo_restores_previous`
- `test_remove_net_for_rerouting`
- `test_remove_segment_then_undo_restores_it`
- `test_revert_to_seq`
- `test_rotate_is_undoable`
- `test_undo_first_place_removes_component`

## tests.test_board.TestIPCIsolationFull
- `test_dielectric_withstand_between_layers`
- `test_internal_clearance_no_pressure_derating`
- `test_ipc_compliance_report`
- `test_voltage_clearance_internal_layer`

## tests.test_board.TestIPCStandards
- `test_ipc6012_annular_ring_and_aspect_ratio`
- `test_ipc7351_land_patterns`
- `test_ipc9592_hv_and_creepage`
- `test_land_pattern_in_gerber`

## tests.test_board.TestImpedance
- `test_impedance_rule_violation`
- `test_width_for_impedance_roundtrip`

## tests.test_board.TestKicadLib
- `test_missing_footprint_raises`
- `test_parse_and_load_footprint`

## tests.test_board.TestKicadPcbAndView
- `test_gerbview_command`
- `test_kicad_pcb_structure`

## tests.test_board.TestKicadWrite
- `test_kicad_mod_structure_and_roundtrip`
- `test_roundtrip_with_kcadlib`
- `test_sym_structure_kicad8`
- `test_tht_pad_drill_in_drill_file`

## tests.test_board.TestLengthMatching
- `test_equal_lengths_pass`
- `test_length_match_violation_then_trombone_fixes`

## tests.test_board.TestMaskSilkPasteOptions
- `test_mask_gerber_swell_exposed_openings_keepout`
- `test_options_stored_and_undoable`
- `test_paste_shrink_and_keepout`
- `test_silk_gerber_text_and_rect`
- `test_silk_on_pad_warning`

## tests.test_board.TestNetClassRules
- `test_custom_clearance_rule`
- `test_net_class_trace_width`
- `test_rules_are_undoable`
- `test_same_net_spacing`

## tests.test_board.TestNetOptions
- `test_net_options_dispatch`
- `test_two_nets_same_length_group`

## tests.test_board.TestOutlineAndNPTH
- `test_default_outline_is_rectangle`
- `test_gerber_default_rectangle_unchanged`
- `test_gerber_polygon_outline_and_drill`
- `test_npth_circle_drc_clearance`
- `test_npth_invalid_args`
- `test_npth_polygon_shape`
- `test_npth_slot_and_component`
- `test_npth_undo_and_remove`
- `test_polygon_outline_drc`
- `test_render_svg_polygon_and_npth`
- `test_router_avoids_npth`
- `test_segment_outside_polygon_detected`
- `test_set_outline_undoable`

## tests.test_board.TestPadGridAlignment
- `test_pad_off_grid_warns_and_aligned_ok`

## tests.test_board.TestPlaneStrategy
- `test_strategy_2l_splits_power_regions`
- `test_strategy_4l`

## tests.test_board.TestPlaneStrategyMultiLayer
- `test_6l_pcb_export_inner_layers`
- `test_layer_order_6l_8l`
- `test_strategy_6l`
- `test_strategy_8l`

## tests.test_board.TestPlanesMCU
- `test_overlapping_planes_detected`
- `test_planes_follow_power_rails_and_connect_pads`
- `test_router_avoids_other_net_plane`

## tests.test_board.TestPlanesUSBIsolation
- `test_isolated_partitions_clean`
- `test_overlap_across_isolation_barrier_detected`

## tests.test_board.TestRender
- `test_render_svg_contains_elements`

## tests.test_board.TestRoutePriority
- `test_priority_orders_route_all`

## tests.test_board.TestRouter
- `test_astar_detours_around_partial_wall`
- `test_astar_returns_none_when_fully_blocked`
- `test_astar_straight`
- `test_astar_uses_via_when_top_blocked`
- `test_connect_net_is_undoable`
- `test_connect_net_makes_drc_connectivity_clean`

## tests.test_board.TestRouterComplexity
- `test_crossing_nets_no_short`
- `test_dense_pad_grid_cross`
- `test_detour_length_vs_straight`
- `test_isolated_pad_in_keepout_fails_cleanly`
- `test_maze_single_passage`
- `test_ripup_and_reroute`

## tests.test_board.TestRoutingKeepOutAndPreplace
- `test_preplace_locks_component`
- `test_routing_keep_out_blocks_traces_not_components`

## tests.test_board.TestRoutingScenarios
- `test_diagonal_only_board_widths`
- `test_direct_link`
- `test_layer_jump_when_both_signal_layers_blocked`
- `test_perpendicular_net_between`
- `test_s_shaped_board_4l`
- `test_s_shaped_diff_pair`

## tests.test_board.TestStatePersistence
- `test_checkpoint_restore`
- `test_missing_file_starts_fresh`
- `test_save_load_roundtrip`

## tests.test_board.TestSvgLogo
- `test_add_logo_gerber_and_undo`
- `test_logo_on_pad_warning_precise`
- `test_parse_subset_and_warnings`
- `test_width_mm_scaling`

## tests.test_board.TestTraceCurrent
- `test_inner_layer_needs_more_width`
- `test_net_options_current_and_drc`
- `test_width_for_current_amps`

## tests.test_board.TestTraceReport
- `test_trace_report_fields_and_clearance`

## tests.test_board.TestTraceWidthGrid
- `test_trace_width_must_be_multiple_of_grid`

## tests.test_board.TestViaTypes
- `test_via_types_and_antipads`

## tests.test_board.TestVoltageIsolation
- `test_ambient_pressure_option_worsens_isolation`
- `test_clearance_for_voltage`
- `test_voltage_clearance_drc`

## tests.test_e2e.TestAutoPlace
- `test_auto_place_arbitrary_rotation`
- `test_auto_place_l_outline_and_cutout`
- `test_auto_place_rc_filter`

## tests.test_e2e.TestBusLengthMatchE2E
- `test_e2e_bus_8_pairs_random_length_matched`

## tests.test_e2e.TestDRCRulesE2E
- `test_e2e_annular_ring`
- `test_e2e_aspect_ratio`
- `test_e2e_dielectric_withstand`
- `test_e2e_diff_pair_skew`
- `test_e2e_diff_pair_width`
- `test_e2e_impedance_mismatch`
- `test_e2e_keep_out`
- `test_e2e_length_match`
- `test_e2e_min_trace_width`
- `test_e2e_min_via_drill`
- `test_e2e_min_via_pad`
- `test_e2e_net_clearance`
- `test_e2e_npth_clearance`
- `test_e2e_pad_grid_alignment`
- `test_e2e_same_net_clearance`
- `test_e2e_silk_on_pad`
- `test_e2e_trace_width_grid`
- `test_e2e_via_type`

## tests.test_e2e.TestEdgeNearSnapE2E
- `test_near_overhang_outside`
- `test_near_snaps_right_edge_with_gap`
- `test_near_works_on_any_outline_shape`

## tests.test_e2e.TestEndToEnd
- `test_rc_filter_full_pipeline`

## tests.test_e2e.TestExampleScript
- `test_rc_filter_bnc_board_script`
- `test_routing_scenarios_demo_e2e`
- `test_simple_routing_demo_e2e`

## tests.test_e2e.TestExoticE2E
- `test_exotic_board_full_pipeline`
- `test_exotic_board_script`

## tests.test_e2e.TestFeaturesE2E
- `test_4l_stackup_via_types_pipeline`
- `test_diff_pair_length_impedance_pipeline`
- `test_routing_keepout_preplace_pipeline`

## tests.test_e2e.TestFootprintDSLE2E
- `test_footprint_dsl_full_pipeline`

## tests.test_e2e.TestFootprintFromLibrary
- `test_preplace_loads_footprint_from_kicad_lib`

## tests.test_e2e.TestGerberStairSmoothingE2E
- `test_staircase_corners_emitted_as_triangles`

## tests.test_e2e.TestGridPitchRule
- `test_grid_never_changes_size`

## tests.test_e2e.TestHighCurrentViaE2E
- `test_top_bottom_pads_40a_vias`

## tests.test_e2e.TestIPCComplianceE2E
- `test_ipc_report_e2e`

## tests.test_e2e.TestKicadLibGet
- `test_lib_get_creates_component_with_pins_and_footprint`

## tests.test_e2e.TestLibWriteE2E
- `test_python_lib_to_kicad_and_back_pipeline`

## tests.test_e2e.TestMaskSilkE2E
- `test_fab_with_silk_and_mask_options`

## tests.test_e2e.TestNearRule
- `test_near_drc_and_placer`

## tests.test_e2e.TestNetlistObjects
- `test_objects_instead_of_strings`

## tests.test_e2e.TestObjectAttributesE2E
- `test_net_and_component_current_attrs`
- `test_net_current_attr_clean`

## tests.test_e2e.TestObjectResolutionE2E
- `test_rules_accept_objects`

## tests.test_e2e.TestPlacementGate
- `test_route_all_refuse_si_placement_en_erreur`

## tests.test_e2e.TestPlanesE2E
- `test_mcu_planes_full_pipeline`
- `test_usb_isolation_full_pipeline`

## tests.test_e2e.TestPowerAwarePlacementAndManualReroute
- `test_manual_reroute_loop`

## tests.test_e2e.TestRingE2E
- `test_check_affiche_stats`
- `test_plan_sur_anneau_epouse_le_contour`
- `test_ring_preplace_edge_place_route_gerber`

## tests.test_e2e.TestSvgLogoE2E
- `test_fab_with_svg_logo`

## tests.test_e2e.TestTopLevelFusion
- `test_board_dsl_at_package_root`

## tests.test_e2e.TestVoltageAttrE2E
- `test_net_voltage_attr_and_pressure`

---

# Inventaire complet des tests et objectifs (à jour avec REQUIREMENTS.md)

## A. Tests unitaires pcbc (329) — en cours de migration sur l'API Rust unique (R14)
| Fichier | Nb | Objectif |
|---|---|---|
| `test_board.py` | 194 | state, persistance, historique, DRC board, export |
| `test_netgen.py` | 23 | netlist, netgen |
| `test_zone_filler.py` | 18 | remplissage de zones |
| `test_pcbc_core.py` | 18 | cœur (schematic, composants, io) |
| `test_object_rules.py` | 14 | règles par objet (net class, groupes, waivers) |
| `test_kicad_interop.py` | 12 | interop KiCad (lecture .kicad_pcb/.kicad_mod) |
| `test_rotation_degree.py` | 9 | rotations de pads/composants |
| `test_misc_coverage.py` | 8 | couverture diverse |
| `test_e2e.py` | 6 | **e2e purs** : passent par `route()`/`unroute()`/`drc_check` uniquement |
| `test_kicad_roundtrip.py` | 5 | roundtrip kicad → pcbc → kicad |
| `test_kicad_compat.py` | 5 | compat kicad |
| `test_drc_regressions.py` | 4 | régressions DRC |
| `test_complex_export.py` | 4 | export design complexe |
| `test_drc_pad_clearance.py` | 3 | clearance pad (OBB) |
| `test_kicad_realworld.py` | 2 | cartes réelles |
| `test_jetson_scenarios.py` | 2 | scénarios Jetson |
| `test_hackrf_scenarios.py` | 2 | scénarios HackRF |

**Exigence R14 : tous ces tests devront appeler la même API Rust unique**
(`route`, `unroute`, `drc_check`) — aucun appel direct à l'API Python de routage.

## B. Tests DRC issus de KiCad (~300, P0/P1/P2) — à porter (R15)
Objectif : couvrir la **correction du DRC** (clearance, court-circuits, trous,
zones, drill, silk…) comme KiCad, chacun en e2e : state JSON → `drc_check` →
assert des violations attendues. Plan : P0 (~50 critiques) d'abord, puis P1, P2.

### B0. Fait — P0 en place (15/15 OK)
`tests/test_kicad_drc_p0.py` : 15 cas P0 e2e via `run_drc` → `pcbc_rust.drc_check` /
`drc_routing` / `drc_connectivity` (R14) — clearance seg-seg / seg-pad / via-seg /
via-via / via-pad, trou de pad (hole_clearance), largeur min, hors-board,
court-circuit, connectivité, NC. **Nouveau règle ajoutée côté Rust** :
clearance via↔cuivre (seg/pad/via) et hole-to-hole dans `drc_routing`
(rust/src/drc.rs) — absent avant, couvert par les tests ci-dessus.
P2 (~150) : couvert par la suite des 396 cas §B1 ci-dessous ; `tests/test_kicad_drc_p2.py` (sélection artisanale 23/38) est remplacé et n'est plus exécuté.

### B1. Suite KiCad dans le périmètre pcbc — en place (R15a)
`tests/test_kicad_drc_*.py` (69 fichiers, générés par `tools/gen_kicad_drc_tests.py`) :
**les 229 cas DRC de KiCad dans le périmètre pcbc** (hors périmètre retirés :
éditeur GUI 118, parseur de document 30, internes moteur 7, parité schéma 4,
exclusions/sauvegarde DRC 6). Boards `qa/data/pcbnew` fetchés à la demande
(`tests/fetch_kicad_drc_data.sh`, non commités — manifeste seul).
État (2026-12-29) : **229 total, 112 OK, 1 FAIL, 116 skip/xfail**.
Seul FAIL : `via_off_center` (3 nets NON_CENTERED — détail de comptabilisation
des extrémités de via excentrées, KiCad issue 22536). Skips restants : cas
programmatiques à porter + règles non couvertes (backdrill, solder mask,
courtyard, net-chain tuning, connection_width) marqués xfail avec la feature
nommée.


### C3. STM32 + anneau de LEDs (P3, hors CI) — `tests/test_stm32_ring_square.py`
STM32 QFP48 + 16 LEDs chaînées en anneau (et variante carrée), 20 nets signaux,
routés net par net via `route(engine=...)` sur **pns** et **kicad**, avec
profiling (ms/net + total). Lancé uniquement avec `RUN_P3=1` (long, hors CI).
Résultat (2026-12-29) : 20/20 nets routés sur les 4 combinaisons ; kicad 0
erreur clearance (42–60 ms), pns plus rapide (29–37 ms) mais 5–11 erreurs
de clearance sur le fan-out fine-pitch du QFP (limitation connue).

## C. Tests de scénarios (e2e, mêmes fonctions `route`/`unroute`/`drc_check`)
| Scénario | Fichier | Objectif |
|---|---|---|
| S1 HackRF (différentiel) | `examples/s1_reroute_one.py` | chaque net de la référence re-routé seul par `route()` dans le contexte S1 → 315/315 (R11) |
| S1 OrangeCrab | idem sur `orangecrab_full_upstream_layout.py` | idem, 2e carte de référence |
| S2 HackRF | `examples/route_hackrf.py` + `resume_route.py` | placement référence + routage auto 100 %, DRC 0 (R6) |
| S3 | scénarios auto placement (`auto_place`) + `route()` | 100 % auto sans référence (R12) |

## D. Moteur PNS KiCad (oracle vendor) — état
- `vendor/kicad-pns/` : code KiCad intact (SHA256SUMS.kicad + check_intact.sh), shims wx/board, driver `oracle/pns_oracle_main.cpp` (ABI C `pns_route_json`), build `build_oracle.sh` -> `build/pns_oracle` + `build/libpns_oracle.so`.
- `pcbc/board/pns_kicad.py` : binding ctypes, entrée unique `route(..., engine="kicad")` (R14/R16/R17).
- **OUVERT** : le driver oracle retourne `segments:[]` (LINE_PLACER::routeHead ne place rien sur le cas test mur) — à finaliser avant les tests de parité bit-exact.
