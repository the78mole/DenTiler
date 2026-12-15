from strictdoc.core.project_config import ProjectConfig


def create_config() -> ProjectConfig:
    return ProjectConfig(
        project_title="DenTiler",
        dir_for_sdoc_cache="output/_cache",
        project_features=[
            "TABLE_SCREEN",
            "TRACEABILITY_SCREEN",
            "DEEP_TRACEABILITY_SCREEN",
            "TRACEABILITY_MATRIX_SCREEN",
            "SEARCH",
            "PROJECT_STATISTICS_SCREEN",
            "CHOICE_STATISTICS_SCREEN",
            "TREE_MAP_SCREEN",
            "DIFF",
            # Links requirements to the source code. The code references the
            # requirements with @relation(UID, scope=...), see
            # CONTRIBUTING.md.
            "REQUIREMENT_TO_SOURCE_TRACEABILITY",
            # Reads Python and Rust with Tree-sitter so that relations can point
            # to functions instead of only to files.
            "SOURCE_FILE_LANGUAGE_PARSERS",
            # ALL_FEATURES does not enable STATIC_EDITING.
            "STATIC_EDITING",
        ],
        grammars={
            "@dentiler": "req/sdoc/grammar.sgra",
        },
        include_doc_paths=[
            "/req/sdoc/",
        ],
        # StrictDoc only scans these files for @relation markers.
        include_source_paths=[
            "/core/src/**.rs",
            "/core/tests/**.rs",
            "/plugin/**.py",
            "/tests/**.py",
            "/tools/**.py",
        ],
    )
