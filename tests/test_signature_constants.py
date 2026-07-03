import importlib
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

import constants


REPO_ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def _external_dronecan_module():
    """Yield installed dronecan package without leaking module/path state to other tests."""
    original_path = list(sys.path)
    previous_dronecan = sys.modules.get('dronecan')
    try:
        filtered: list[str] = []
        for entry in original_path:
            candidate = Path.cwd() if entry == '' else Path(entry)
            try:
                if candidate.resolve() == REPO_ROOT:
                    continue
            except Exception:
                # Keep non-filesystem path entries untouched.
                pass
            filtered.append(entry)

        sys.path = filtered
        if 'dronecan' in sys.modules:
            del sys.modules['dronecan']
        yield importlib.import_module('dronecan')
    finally:
        sys.path = original_path
        if previous_dronecan is None:
            sys.modules.pop('dronecan', None)
        else:
            sys.modules['dronecan'] = previous_dronecan


def _configured_signature_specs() -> dict[str, tuple[int, int, int]]:
    """
    Returns mapping:
      base_name -> (dtid, kind, expected_signature)
    where kind is 0 for service and 1 for message.
    """
    service_bases = {
        'DRONECAN_GETNODEINFO',
        'DRONECAN_VHF_ACTION',
    }

    specs: dict[str, tuple[int, int, int]] = {}
    for name in dir(constants):
        if not name.startswith('DRONECAN_') or not name.endswith('_SIGNATURE'):
            continue

        base = name[:-len('_SIGNATURE')]
        dtid_name = f'{base}_DTID'
        if not hasattr(constants, dtid_name):
            continue

        dtid = getattr(constants, dtid_name)
        expected_signature = getattr(constants, name)
        kind = 0 if base in service_bases else 1
        specs[base] = (dtid, kind, expected_signature)

    return specs


class TestSignatureConstants(unittest.TestCase):
    def test_signature_constants_match_dsdl(self) -> None:
        with _external_dronecan_module() as dronecan_pkg:
            dronecan_pkg.load_dsdl(str(REPO_ROOT / 'dsdl'))

            specs = _configured_signature_specs()
            self.assertGreater(len(specs), 0, 'No DRONECAN_*_SIGNATURE constants found to verify')

            for base, (dtid, kind, expected_signature) in sorted(specs.items()):
                with self.subTest(base=base, dtid=dtid, kind=kind):
                    key = (dtid, kind)
                    self.assertIn(
                        key,
                        dronecan_pkg.DATATYPES,
                        f'Missing datatype key {key} for {base} in loaded DSDL',
                    )
                    actual_signature = dronecan_pkg.DATATYPES[key].get_data_type_signature()
                    self.assertEqual(
                        expected_signature,
                        actual_signature,
                        (
                            f'{base} signature mismatch: '
                            f'expected {expected_signature:#018x}, actual {actual_signature:#018x}'
                        ),
                    )
