"""Configuration tests use temporary files with synthetic credentials only."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import traceback
import unittest
from unittest.mock import patch

from f1_assistant.config import (
    ConfigurationError, GroqSettings, Neo4jSettings, load_settings,
    read_env_file, read_neo4j_config,
)
from f1_assistant.serialization import to_json


class LegacyConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "config.txt"

    def write_config(self, content):
        self.path.write_text(content, encoding="utf-8-sig")
        return self.path

    def test_m2_format_preserves_password_characters_and_optional_database(self):
        self.write_config(
            "# Comment\n\nuri = bolt://localhost:7687\nusername = tester\n"
            "PASSWORD = synthetic=#secret\nDATABASE = sample\n"
        )
        values = read_neo4j_config(self.path)
        self.assertEqual(values["PASSWORD"], "synthetic=#secret")
        self.assertEqual(values["DATABASE"], "sample")
        self.assertEqual(values["USERNAME"], "tester")

    def test_no_database_name_is_invented(self):
        self.write_config("URI=bolt://localhost:7687\nUSERNAME=tester\nPASSWORD=synthetic")
        self.assertNotIn("DATABASE", read_neo4j_config(self.path))

    def test_legacy_quotes_are_literal_and_unrelated_keys_are_ignored(self):
        self.write_config('PASSWORD="synthetic"\nUNRELATED=unused\n')
        self.assertEqual(read_neo4j_config(self.path), {"PASSWORD": '"synthetic"'})

    def test_parse_errors_do_not_echo_lines_or_keys(self):
        for content in (
            "synthetic-secret-without-equals",
            "=synthetic-secret",
            "synthetic-secret=first\nSYNTHETIC-SECRET=second",
        ):
            with self.subTest(content=content):
                self.write_config(content)
                with self.assertRaises(ConfigurationError) as caught:
                    read_neo4j_config(self.path)
                self.assertNotIn("synthetic-secret", str(caught.exception).lower())

    def test_file_errors_suppress_sensitive_path_and_decoder_details(self):
        for path in (self.path.parent / "synthetic-secret-missing.txt", self.path):
            if path == self.path:
                path.write_bytes(b"\xff\xfeinvalid-secret-encoding")
            try:
                read_neo4j_config(path)
            except ConfigurationError as error:
                rendered = "".join(traceback.format_exception(error))
                self.assertNotIn("synthetic-secret-missing", rendered)
                self.assertNotIn("invalid-secret-encoding", rendered)
            else:
                self.fail("Invalid configuration file should fail")

    def test_secret_settings_have_safe_repr_and_cannot_enter_shared_json(self):
        neo4j = Neo4jSettings(uri="bolt://localhost:7687", username="synthetic-user",
                             password="synthetic-password")
        groq = GroqSettings(api_key="synthetic-api-key")
        self.assertNotIn("synthetic", repr(neo4j))
        self.assertNotIn("synthetic", repr(groq))
        for settings in (neo4j, groq):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                to_json(settings)
        self.assertFalse(GroqSettings().configured)


class SettingsLoaderTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def legacy(self):
        return self.write(
            "Milestone 2/config.txt",
            "URI=bolt://localhost:7687\nUSERNAME=legacy-user\n"
            "PASSWORD=synthetic-legacy-password\nDATABASE=legacy-database\n",
        )

    def test_process_overrides_dotenv_overrides_legacy_per_field(self):
        self.legacy()
        self.write(".env", "NEO4J_USERNAME=dotenv-user\n"
                   "NEO4J_PASSWORD=synthetic-dotenv-password\nGROQ_API_KEY=synthetic-key\n")
        settings = load_settings(project_root=self.root,
                                 environ={"NEO4J_PASSWORD": "synthetic-process-password"})
        self.assertEqual(settings.neo4j.uri, "bolt://localhost:7687")
        self.assertEqual(settings.neo4j.username, "dotenv-user")
        self.assertEqual(settings.neo4j.password, "synthetic-process-password")
        self.assertEqual(settings.neo4j.database, "legacy-database")
        self.assertTrue(settings.groq.configured)

    def test_missing_services_are_unconfigured_and_default_paths_are_repo_relative(self):
        settings = load_settings(project_root=self.root, environ={})
        self.assertIsNone(settings.neo4j)
        self.assertFalse(settings.groq.configured)
        self.assertEqual(settings.paths.data_dir, self.root / "Milestone 1/data")
        self.assertEqual(settings.paths.model_bundle,
                         self.root / "Milestone 1/models/final_inference_models.joblib")
        self.assertEqual(settings.paths.cache_dir, self.root / ".cache")
        self.assertEqual(settings.paths.log_dir, self.root / "logs")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_relative_overrides_use_root_and_absolute_paths_stay_absolute(self):
        absolute = self.root / "external-log-folder"
        settings = load_settings(project_root=self.root, environ={
            "F1_DATA_DIR": "custom/data", "F1_MODEL_BUNDLE": "custom/model.joblib",
            "F1_CACHE_DIR": "cache", "F1_LOG_DIR": str(absolute),
        })
        self.assertEqual(settings.paths.data_dir, self.root / "custom/data")
        self.assertEqual(settings.paths.model_bundle, self.root / "custom/model.joblib")
        self.assertEqual(settings.paths.cache_dir, self.root / "cache")
        self.assertEqual(settings.paths.log_dir, absolute)
        self.assertFalse(absolute.exists())

    def test_dotenv_path_setting_is_overridden_by_process_environment(self):
        self.write(".env", "F1_CACHE_DIR=file-cache\nF1_DATA_DIR=file-data\n")
        settings = load_settings(project_root=self.root, environ={"F1_CACHE_DIR": "env-cache"})
        self.assertEqual(settings.paths.cache_dir, self.root / "env-cache")
        self.assertEqual(settings.paths.data_dir, self.root / "file-data")

    def test_explicit_legacy_file_is_required_and_overrides_default_selection(self):
        self.legacy()
        self.write("alternate.txt", "URI=bolt://localhost:7687\nUSERNAME=alternate\nPASSWORD=synthetic")
        self.write(".env", "NEO4J_CONFIG_FILE=alternate.txt\n")
        settings = load_settings(project_root=self.root, environ={})
        self.assertEqual(settings.neo4j.username, "alternate")
        self.assertIsNone(settings.neo4j.database)
        with self.assertRaises(ConfigurationError):
            load_settings(project_root=self.root, environ={"NEO4J_CONFIG_FILE": "missing.txt"})

    def test_partial_credentials_are_not_silently_treated_as_no_database(self):
        for values in ({"NEO4J_URI": "bolt://localhost:7687"},
                       {"NEO4J_DATABASE": "sample"}):
            with self.subTest(values=values), self.assertRaises(ConfigurationError):
                load_settings(project_root=self.root, environ=values)

    def test_explicit_blanks_override_lower_sources(self):
        self.legacy()
        self.write(".env", "GROQ_API_KEY=synthetic-file-key\n")
        settings = load_settings(project_root=self.root,
                                 environ={"GROQ_API_KEY": "", "NEO4J_DATABASE": ""})
        self.assertFalse(settings.groq.configured)
        self.assertIsNone(settings.neo4j.database)
        with self.assertRaises(ConfigurationError):
            load_settings(project_root=self.root, environ={"NEO4J_PASSWORD": ""})

    def test_blank_path_is_rejected_without_echoing_other_values(self):
        for name in ("F1_DATA_DIR", "F1_MODEL_BUNDLE", "F1_CACHE_DIR", "F1_LOG_DIR",
                     "NEO4J_CONFIG_FILE"):
            with self.subTest(name=name), self.assertRaises(ConfigurationError):
                load_settings(project_root=self.root, environ={name: ""})

    def test_invalid_or_credential_bearing_uris_have_sanitized_errors(self):
        for uri in ("synthetic-password", "bolt://user:synthetic-password@localhost:7687",
                    "bolt://localhost:99999", "bolt://[invalid", "bolt://local host:7687"):
            with self.subTest(uri=uri):
                try:
                    load_settings(project_root=self.root, environ={
                        "NEO4J_URI": uri, "NEO4J_USERNAME": "tester", "NEO4J_PASSWORD": "synthetic",
                    })
                except ConfigurationError as error:
                    self.assertNotIn("synthetic-password", "".join(traceback.format_exception(error)))
                else:
                    self.fail("Invalid URI should fail")

    def test_env_file_quotes_comments_export_and_literal_special_characters(self):
        path = self.write(".env", "# comment\nexport NEO4J_USERNAME = tester # comment\n"
                          "NEO4J_PASSWORD=' a # b=$VALUE ' # comment\n"
                          'F1_DATA_DIR="folder\\data"\nGROQ_API_KEY=key#suffix\n')
        values = read_env_file(path)
        self.assertEqual(values["NEO4J_USERNAME"], "tester")
        self.assertEqual(values["NEO4J_PASSWORD"], " a # b=$VALUE ")
        self.assertEqual(values["F1_DATA_DIR"], "folder\\data")
        self.assertEqual(values["GROQ_API_KEY"], "key#suffix")

    def test_invalid_dotenv_fails_without_exposing_raw_values(self):
        for text in ("GROQ_API_KEY='synthetic-secret", "bad key=synthetic-secret",
                     "GROQ_API_KEY=synthetic-secret\nGROQ_API_KEY=other",
                     'GROQ_API_KEY="synthetic-secret" trailing-text'):
            with self.subTest(text=text):
                self.write(".env", text)
                with self.assertRaises(ConfigurationError) as caught:
                    load_settings(project_root=self.root, environ={})
                self.assertNotIn("synthetic-secret", str(caught.exception))

    def test_environment_is_read_only_and_injected_mapping_is_isolated(self):
        self.write(".env", "GROQ_API_KEY=synthetic-file-key\n")
        with patch.dict(os.environ, {"GROQ_API_KEY": "synthetic-process-key"}, clear=True):
            before = dict(os.environ)
            settings = load_settings(project_root=self.root)
            self.assertEqual(settings.groq.api_key, "synthetic-process-key")
            isolated = load_settings(project_root=self.root, environ={})
            self.assertEqual(isolated.groq.api_key, "synthetic-file-key")
            self.assertEqual(dict(os.environ), before)

    def test_no_import_time_configuration_or_service_imports(self):
        script = """
import sys
from unittest.mock import patch
with patch('pathlib.Path.read_text', side_effect=AssertionError('file read')), \\
     patch('pathlib.Path.resolve', side_effect=AssertionError('path resolution')), \\
     patch('pathlib.Path.exists', side_effect=AssertionError('file check')):
    import f1_assistant.config
assert not any(name in sys.modules for name in ('neo4j', 'groq', 'joblib', 'streamlit'))
"""
        child_environment = dict(os.environ)
        child_environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                                env=child_environment)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
