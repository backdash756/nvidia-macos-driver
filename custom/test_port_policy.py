#!/usr/bin/env python3
"""Exercise the acceptance inventory and fail-closed release planning."""
from copy import deepcopy
from unittest.mock import patch

import port

config, plan = port.release('3.3')
historical = port.historical_patch_commits(config, plan)
assert len(historical) >= 13
accepted = '81e7ce778180520a097d4f1a3fcb7cb1f7fc36db'
assert historical[accepted] == 'NM-HDA-MSI-NATIVE-PM'
for commit, key in historical.items():
    assert port.commit_patch_tags(commit, historical) == [key]
    with patch('port.git', return_value=f'Port\n\n(cherry picked from commit {commit})'):
        assert port.commit_patch_tags('candidate', historical) == [key]
    with patch('port.git', return_value=f'Custom-Patch: WRONG\n\n(cherry picked from commit {commit})'):
        try:
            port.commit_patch_tags('candidate', historical)
        except ValueError:
            pass
        else:
            raise AssertionError('conflicting patch identity accepted')


def rejected(mutator, expected):
    altered = deepcopy(config)
    mutator(altered)
    with patch('port.inventory', return_value=altered):
        try:
            port.release('3.3')
        except ValueError as error:
            assert expected in str(error), error
        else:
            raise AssertionError(f'incomplete plan accepted: {expected}')


rejected(lambda c: c['releases']['3.3']['patches'].pop('NM-HDA-MSI-NATIVE-PM'), 'release plan must account')
rejected(lambda c: c['releases']['3.3']['patches']['NM-HDA-MSI-NATIVE-PM']['files'].clear(), 'missing reference file digests')

def missing_test(c):
    plan = c['releases']['3.3']
    test = 'tools/test_hda_msi_repair.cpp'
    plan['tests'].remove(test)
    plan['patches']['NM-HDA-MSI-REPAIR']['tests'].remove(test)


rejected(missing_test, 'missing reference regression tests')
print('PASS: historical patch identities, missing dispositions, hashes and tests are rejected')
