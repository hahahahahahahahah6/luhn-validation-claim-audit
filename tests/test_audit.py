import doctest
import json
from pathlib import Path
import pkgutil
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from luhn_validation_claim_audit.audit import audit, claims, evidence, prose
from luhn_validation_claim_audit.phrases import (
    LUHNVALIDATION,
    NOLUHNVALIDATION,
    GENERIC_NAMES,
    README_PROSE_BAN,
)

ROOT = Path(__file__).resolve().parents[1]

VALID = [
    '79927398713', '49927398716', '1234567812345670', '78949',
    '378282246310005', '371449635398431', '6011111111111117',
    '3530111333300000', '6759649826438453', '00000000000', '0', '00',
    '18', '59', '42',
]
WRONG_CHECK = [
    '79927398714', '78948', '7992739871', '799273987130',
    '00000000001', '19', '10',
]
BAD_FORMAT = [
    '', 'abc', '7992739871X', '7992 7398713', '7992-7398713',
    ' 79927398713', '79927398713 ', '79927398713\t', '79927398713\n',
    '79927398713\u200b', '79927398713\x00', '79927398713_',
    '79927398713+',
    '\uff17\uff19\uff19\uff12\uff17\uff13\uff19\uff18\uff17\uff11\uff13',
    '\u0667\u0669\u0669\u0662\u0667\u0663\u0666\u0661\u0666\u0668\u0662',
]
NOT_STRINGS = [
    None, 0, 0.0, True, 79927398713.0, b'79927398713', {'a': 1},
    ['79927398713'], ('79927398713',), {'79927398713'},
    {'79927398713': 1},
]
FOUR_PROBES = ['79927398713', '79927398714', '00000000000', '7992739871']

HAND_ROLLED_EXACT = (
    'def check(number):\n'
    '    total = 0\n'
    '    for i, ch in enumerate(reversed(number)):\n'
    '        d = int(ch)\n'
    '        if i % 2 == 1:\n'
    '            d *= 2\n'
    '            if d > 9:\n'
    '                d -= 9\n'
    '        total += d\n'
    '    return total % 10 == 0\n'
)
HAND_ROLLED_SLICES = (
    'def check(number):\n'
    '    digits = [int(c) for c in number]\n'
    '    total = sum(digits[-1::-2]) + sum(sum(divmod(2 * d, 10)) for d in digits[-2::-2])\n'
    '    return total % 10 == 0\n'
)
HAND_ROLLED_TOGGLE = (
    'def check(number):\n'
    '    total = 0\n'
    '    alt = False\n'
    '    for ch in reversed(number):\n'
    '        d = int(ch)\n'
    '        if alt:\n'
    '            d = d * 2\n'
    '            if d > 9:\n'
    '                d = d - 9\n'
    '        total += d\n'
    '        alt = not alt\n'
    '    return total % 10 == 0\n'
)


class AuditTests(unittest.TestCase):
    def test_lists(self):
        for values, size in ((LUHNVALIDATION, 50), (NOLUHNVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(values), size)
            self.assertEqual(len(set(values)), size)
        self.assertEqual(len(README_PROSE_BAN), 74)
        self.assertEqual(list(README_PROSE_BAN), list(LUHNVALIDATION) + list(NOLUHNVALIDATION))
        self.assertFalse(set(LUHNVALIDATION) & set(NOLUHNVALIDATION))
        self.assertFalse(set(GENERIC_NAMES) & set(LUHNVALIDATION))
        self.assertFalse(set(GENERIC_NAMES) & set(NOLUHNVALIDATION))
        for value in NOLUHNVALIDATION:
            with self.subTest(value=value):
                self.assertTrue(any(yes in value for yes in LUHNVALIDATION))
        for name in GENERIC_NAMES:
            with self.subTest(name=name):
                self.assertIn(name.replace('_', ' '), LUHNVALIDATION)

    def test_claims(self):
        for value in LUHNVALIDATION:
            with self.subTest(value=value):
                self.assertEqual(claims(value), (True, False))
        for value in NOLUHNVALIDATION:
            with self.subTest(value=value):
                self.assertEqual(claims(value), (False, True))
        self.assertEqual(claims('does not validate luhn'), (False, True))
        self.assertEqual(claims(prose('```\nvalidate luhn\n```')), (False, False))
        self.assertEqual(claims('`validate luhn`'), (True, False))
        self.assertEqual(claims('do not validate luhn'), (True, False))
        for value, result in [
            ('documented luhn validation claim false', (True, False)),
            ('luhn validation claim audit', (True, False)),
            ('documented no luhn validation claim false', (False, True)),
        ]:
            with self.subTest(value=value):
                self.assertEqual(claims(value), result)

    def test_stdnum(self):
        for source in [
            'from stdnum.luhn import validate\nvalidate(x)',
            'from stdnum.luhn import is_valid\nis_valid(x)',
            'from stdnum.luhn import validate as v\nv(x)',
            'import stdnum.luhn\nstdnum.luhn.validate(x)',
            'import stdnum.luhn as x\nx.is_valid(y)',
            'from stdnum import luhn\nluhn.validate(x)',
            'import stdnum\nstdnum.luhn.validate(x)',
            'import luhn\nluhn.verify(x)',
            'import validators\nvalidators.card_number(x)',
        ]:
            with self.subTest(source=source):
                self.assertTrue(evidence(source))
        for source in [
            'validate(x)',
            'other.validate(x)',
            'other.is_valid(x)',
            'from stdnum.luhn import validate\ndef validate(x): pass\nvalidate(x)',
        ]:
            with self.subTest(source=source):
                self.assertFalse(evidence(source))
        try:
            from stdnum import luhn
            from stdnum import verhoeff, damm
            from stdnum.iso7064 import mod_11_10, mod_11_2
        except ImportError:
            self.skipTest('python-stdnum unavailable')
        for value in VALID:
            with self.subTest(live=value):
                self.assertTrue(luhn.is_valid(value))
        for value in WRONG_CHECK + BAD_FORMAT:
            with self.subTest(live=value):
                self.assertFalse(luhn.is_valid(value))
        for value in NOT_STRINGS + [123]:
            with self.subTest(live=value):
                self.assertFalse(luhn.is_valid(value))
        self.assertTrue(luhn.is_valid(79927398713))
        self.assertTrue(luhn.is_valid(18))
        self.assertFalse(luhn.is_valid(123))
        for value in VALID:
            with self.subTest(live=value):
                self.assertEqual(luhn.validate(value), value)
        self.assertEqual(luhn.validate(79927398713), 79927398713)
        self.assertIsInstance(luhn.validate(79927398713), int)
        self.assertEqual(luhn.validate(18), 18)
        self.assertIsInstance(luhn.validate(18), int)
        for value in WRONG_CHECK + [123]:
            with self.subTest(live=value):
                with self.assertRaises(luhn.InvalidChecksum):
                    luhn.validate(value)
        for value in BAD_FORMAT + NOT_STRINGS:
            with self.subTest(live=value):
                with self.assertRaises(luhn.InvalidFormat):
                    luhn.validate(value)
        for prefix, digit in [
            ('7992739871', '3'), ('4992739871', '6'),
            ('123456781234567', '0'), ('7894', '9'),
            ('37828224631000', '5'), ('601111111111111', '7'),
            ('353011133330000', '0'), ('675964982643845', '3'),
            ('', '0'), ('0', '0'), ('12345678901234567890', '6'),
            ('79927398713', '8'), ('78949', '5'),
        ]:
            with self.subTest(live=prefix):
                self.assertEqual(luhn.calc_check_digit(prefix), digit)
        self.assertEqual(luhn.calc_check_digit(123), '0')
        for bad, error in [
            ('abc', ValueError), (None, ValueError), (True, ValueError),
        ]:
            with self.subTest(live=bad):
                with self.assertRaises(error):
                    luhn.calc_check_digit(bad)
        with self.assertRaises(IndexError):
            luhn.calc_check_digit('1', alphabet='')
        for args, total in [
            (('7894',), 6), (('79927398713',), 0),
            (('79927398714',), 1), (('7992739871',), 6),
            (('1234',), 14), (('deadbeef',), 12), (('',), 0),
            ((123,), 8),
        ]:
            with self.subTest(live=args):
                kwargs = {}
                if args[0] in ('1234', 'deadbeef'):
                    kwargs = {'alphabet': '0123456789abcdef'}
                self.assertEqual(luhn.checksum(*args, **kwargs), total)
        for bad in [None, 'abc', True, 0.0, b'79927398713']:
            with self.subTest(live=bad):
                with self.assertRaises(ValueError):
                    luhn.checksum(bad)
        for args in [
            ('1234', {'alphabet': '0123456789abcdef'}),
            ('78949', {'alphabet': '0123456789abcdef'}),
        ]:
            with self.subTest(live=args):
                with self.assertRaises(luhn.InvalidChecksum):
                    luhn.validate(args[0], **args[1])
        for name, want in [
            ('calc_check_digit', True), ('checksum', True),
            ('compact', False), ('format', False), ('clean', False),
            ('isdigits', False), ('get_birth_date', False),
            ('get_gender', False), ('mask', False), ('split', False),
            ('to_isin', False), ('from_isin', False),
            ('get_check_digit', False), ('calc_check_digits', False),
        ]:
            with self.subTest(live=name):
                self.assertEqual(hasattr(luhn, name), want)
        self.assertEqual(
            sorted(n for n in dir(luhn) if not n.startswith('_')),
            ['InvalidChecksum', 'InvalidComponent', 'InvalidFormat',
             'InvalidLength', 'ValidationError', 'annotations',
             'calc_check_digit', 'checksum', 'is_valid', 'validate'],
        )
        base = '1234567890' * 9 + '123456789'
        hundred = base + luhn.calc_check_digit(base)
        self.assertEqual(len(hundred), 100)
        self.assertTrue(luhn.is_valid(hundred))
        self.assertEqual(luhn.validate(hundred), hundred)
        self.assertEqual(
            sum(1 for i in range(100) if luhn.is_valid('%02d' % i)), 10)
        for digit in range(10):
            with self.subTest(live=digit):
                self.assertEqual(luhn.is_valid(str(digit)), digit == 0)
        random.seed(350)
        numbers = []
        for _ in range(500):
            length = random.randint(4, 19)
            stem = ''.join(random.choice('0123456789') for _ in range(length - 1))
            numbers.append(stem + luhn.calc_check_digit(stem))
        self.assertEqual(sum(1 for n in numbers if luhn.is_valid(n)), 500)
        self.assertEqual(sum(1 for n in numbers if verhoeff.is_valid(n)), 53)
        self.assertEqual(sum(1 for n in numbers if damm.is_valid(n)), 49)
        self.assertEqual(sum(1 for n in numbers if mod_11_10.is_valid(n)), 49)
        self.assertEqual(sum(1 for n in numbers if mod_11_2.is_valid(n)), 45)
        counts = {}
        for n in numbers:
            counts[n[-1]] = counts.get(n[-1], 0) + 1
        self.assertEqual(sorted(counts), [str(d) for d in range(10)])
        for digit, count in counts.items():
            with self.subTest(live=digit):
                self.assertTrue(42 <= count <= 60)
        random.seed(350)
        spread = {}
        for _ in range(20000):
            length = random.randint(4, 19)
            stem = ''.join(random.choice('0123456789') for _ in range(length - 1))
            digit = luhn.calc_check_digit(stem)
            spread[digit] = spread.get(digit, 0) + 1
        self.assertEqual(min(spread.values()), 1939)
        self.assertEqual(max(spread.values()), 2094)
        random.seed(1350)
        raised = set()
        for _ in range(1000):
            length = random.randint(0, 20)
            text = ''.join(random.choice('0123456789abcXYZ ') for _ in range(length))
            try:
                luhn.validate(text)
            except Exception as exc:
                raised.add(type(exc).__name__)
        self.assertEqual(raised, {'InvalidChecksum', 'InvalidFormat'})
        result = doctest.testmod(luhn, optionflags=doctest.IGNORE_EXCEPTION_DETAIL)
        self.assertEqual((result.attempted, result.failed), (6, 0))

    def test_routes(self):
        for source in [
            'from stdnum.luhn import is_valid as v\nv(x)',
            'import stdnum\nstdnum.luhn.validate(x)',
            'from stdnum import luhn\nluhn.validate(x)',
            'from luhn import verify\nverify(x)',
            'import luhn as x\nx.verify(y)',
            'from validators import card_number\ncard_number(x)',
            'from validators import card_number as cn\ncn(x)',
            'import validators.card\nvalidators.card.card_number(x)',
            'from validators import card\ncard.card_number(x)',
            'from foo import validate_luhn\nvalidate_luhn(x)',
            'import foo\nfoo.luhn_check(x)',
            'x = object()\nx.validate_luhn(v)',
            HAND_ROLLED_EXACT,
            HAND_ROLLED_SLICES,
            HAND_ROLLED_TOGGLE,
        ]:
            with self.subTest(source=source[:60]):
                self.assertTrue(evidence(source))
        for source in [
            'def check(number):\n    return sum(int(c) for c in number) % 10 == 0\n',
            'def check(number):\n    total = 0\n    for i, ch in enumerate(number):\n        d = int(ch)\n        if i % 2 == 0:\n            d *= 2\n            if d > 9:\n                d -= 9\n        total += d\n    return total % 10 == 0\n',
            'def check(number):\n    total = 0\n    for ch in reversed(number):\n        d = int(ch) * 2\n        if d > 9:\n            d -= 9\n        total += d\n    return total % 10 == 0\n',
            'def check(number):\n    total = 0\n    for i, ch in enumerate(reversed(number)):\n        d = int(ch)\n        if i % 2 == 1:\n            d *= 2\n        total += d\n    return total % 10 == 0\n',
            'def checksum(number):\n    digits = list(map(int, number))\n    odd_sum = sum(digits[-1::-2])\n    even_sum = sum([sum(divmod(2 * d, 10)) for d in digits[-2::-2]])\n    return (odd_sum + even_sum) % 10\n',
        ]:
            with self.subTest(source=source[:60]):
                self.assertFalse(evidence(source))
        try:
            import luhn
            import validators
            from stdnum import luhn as stdluhn
        except ImportError:
            self.skipTest('luhn, validators or python-stdnum unavailable')
        self.assertFalse(hasattr(stdluhn, 'compact'))
        self.assertFalse(hasattr(stdluhn, 'format'))
        for value in ['79927398713', '356938035643809', '0', '00', '00000000000', '']:
            with self.subTest(live=value):
                self.assertTrue(luhn.verify(value))
        for value in ['79927398714', '534618613411236', '5']:
            with self.subTest(live=value):
                self.assertFalse(luhn.verify(value))
        for bad, error in [
            ('abc', ValueError), (None, TypeError), (79927398713, TypeError),
            ('7992 7398713', ValueError),
        ]:
            with self.subTest(live=bad):
                with self.assertRaises(error):
                    luhn.verify(bad)
        for value in ['79927398713', '00000000000', '378282246310005',
                      '6011111111111117', '4111111111111111',
                      '4242424242424242']:
            with self.subTest(live=value):
                self.assertTrue(validators.card_number(value))
        for value in ['79927398714', '7992739871', '4242424242424241',
                      '', 'abc', None]:
            with self.subTest(live=value):
                self.assertIsInstance(
                    validators.card_number(value), validators.ValidationError)
        result = doctest.testmod(luhn, optionflags=doctest.IGNORE_EXCEPTION_DETAIL)
        self.assertEqual((result.attempted, result.failed), (5, 0))

    def test_not_evidence(self):
        for source in [
            'from stdnum.luhn import calc_check_digit\ncalc_check_digit(x)',
            'from stdnum.luhn import checksum\nchecksum(x)',
            'import luhn\nluhn.generate(x)',
            'import luhn\nluhn.append(x)',
            'import luhn\nluhn.checksum(x)',
            'import validators\nvalidators.visa(x)',
            'import validators\nvalidators.mastercard(x)',
            'import validators\nvalidators.amex(x)',
            'import validators\nvalidators.discover(x)',
            'import validators\nvalidators.diners(x)',
            'import validators\nvalidators.jcb(x)',
            'import validators\nvalidators.unionpay(x)',
            'import validators\nvalidators.isin(x)',
            'import validators\nvalidators.card(x)',
            'from stdnum import verhoeff\nverhoeff.is_valid(x)',
            'from stdnum import damm\ndamm.is_valid(x)',
            'from stdnum.iso7064 import mod_11_10\nmod_11_10.is_valid(x)',
            'from stdnum.iso7064 import mod_11_2\nmod_11_2.is_valid(x)',
            'from stdnum import imei\nimei.validate(x)',
            'from stdnum import meid\nmeid.is_valid(x)',
            'from stdnum.fi import hetu\nhetu.is_valid(x)',
            'from stdnum.de import idnr\nidnr.is_valid(x)',
            'from stdnum.hr import oib\noib.is_valid(x)',
            'from stdnum.dk import cvr\ncvr.is_valid(x)',
            'from stdnum.ua import edrpou\nedrpou.is_valid(x)',
            'from stdnum.ar import cuit\ncuit.is_valid(x)',
            'from stdnum.de import stnr\nstnr.is_valid(x)',
            'from stdnum.li import peid\npeid.is_valid(x)',
            'from stdnum.do import cedula\ncedula.is_valid(x)',
            'from stdnum.ch import esr\nesr.is_valid(x)',
            'from stdnum.pt import cc\ncc.is_valid(x)',
            'import re\nre.match(pattern, x)',
            'import subprocess\nsubprocess.run(["check", x])',
            '"validate_luhn(x)"',
            '# validate luhn in a comment',
            'from stdnum.luhn import validate',
            'validate(x)',
            'validate',
            'is_handle(x)',
            'x.is_lsid(y)',
            'len(x) == 11',
            'x.isdigit()',
            'from stdnum.luhn import validate\nvalidate = lambda x: x\nvalidate(x)',
            'import stdnum.luhn as x\nx = 1\nx.validate(y)',
            'this is invalid syntax !!!',
        ]:
            with self.subTest(source=source[:60]):
                self.assertFalse(evidence(source))
        try:
            import luhn
            import validators
            from validators import ValidationError
            from stdnum import luhn as stdluhn
            from stdnum import verhoeff, damm, imei, meid
            from stdnum.iso7064 import mod_11_10, mod_11_2
            from stdnum.fi import hetu
            from stdnum.de import idnr
            from stdnum.hr import oib
            from stdnum.dk import cvr
            from stdnum.ua import edrpou
            from stdnum.ar import cuit
            import idutils
            import stdnum
        except ImportError:
            self.skipTest('luhn, validators, idutils or python-stdnum unavailable')
        self.assertEqual(stdluhn.calc_check_digit('7992739871'), '3')
        self.assertEqual(stdluhn.calc_check_digit(''), '0')
        self.assertEqual(stdluhn.checksum('7894'), 6)
        self.assertEqual(stdluhn.checksum(''), 0)
        self.assertEqual(luhn.generate('7992739871'), 3)
        self.assertEqual(luhn.generate(''), 0)
        self.assertEqual(luhn.append('7992739871'), '79927398713')
        self.assertEqual(luhn.append(''), '0')
        self.assertEqual(luhn.checksum('79927398713'), 0)
        self.assertEqual(luhn.checksum(''), 0)
        for name in ['visa', 'mastercard', 'amex', 'discover', 'diners',
                     'jcb', 'unionpay']:
            for probe in FOUR_PROBES:
                with self.subTest(live=(name, probe)):
                    self.assertIsInstance(getattr(validators, name)(probe), ValidationError)
        self.assertTrue(validators.amex('378282246310005'))
        for probe in FOUR_PROBES:
            with self.subTest(live=probe):
                self.assertIsInstance(validators.isin(probe), ValidationError)
        with self.assertRaises(TypeError):
            validators.card('x')
        for name in ['luhn', 'is_luhn', 'luhn_check', 'check_luhn',
                     'validate_luhn', 'luhn_valid', 'mod10', 'mod_10',
                     'is_credit_card']:
            with self.subTest(live=name):
                self.assertFalse(hasattr(validators, name))
        self.assertTrue(hasattr(validators, 'card_number'))
        self.assertIn('card_number', validators.__all__)
        self.assertFalse(any('luhn' in attr for attr in dir(validators)))
        self.assertTrue(verhoeff.is_valid('78949'))
        self.assertFalse(verhoeff.is_valid('79927398713'))
        self.assertFalse(damm.is_valid('79927398713'))
        self.assertFalse(mod_11_10.is_valid('79927398713'))
        self.assertFalse(mod_11_2.is_valid('79927398713'))
        self.assertTrue(imei.is_valid('378282246310005'))
        self.assertTrue(imei.is_valid('4111111111111111'))
        self.assertTrue(meid.is_valid('378282246310005'))
        self.assertFalse(meid.is_valid('4111111111111111'))
        for module in [hetu, idnr, oib, cvr, edrpou, cuit]:
            for probe in ['79927398713', '7992739871']:
                with self.subTest(live=(module.__name__, probe)):
                    self.assertFalse(module.is_valid(probe))
        self.assertFalse(hasattr(idutils, 'is_luhn'))
        for probe in FOUR_PROBES:
            with self.subTest(live=probe):
                self.assertTrue(idutils.is_pmid(probe))
                self.assertEqual(idutils.detect_identifier_schemes(probe), ['pmid'])
                self.assertEqual(idutils.normalize_pid(probe, 'luhn'), probe)
                self.assertEqual(idutils.to_url(probe, 'luhn'), '')
        base = '1234567890' * 9 + '123456789'
        hundred = base + stdluhn.calc_check_digit(base)
        probes = {
            'valid': '79927398713', 'wrong': '79927398714',
            'zero': '00000000000', 'short': '7992739871',
            'amex': '378282246310005', 'visa': '4111111111111111',
            'hundred': hundred,
        }
        expected = {
            'valid': ['stdnum.ch.esr', 'stdnum.de.stnr', 'stdnum.do.cedula',
                      'stdnum.li.peid', 'stdnum.luhn', 'stdnum.pt.cc'],
            'wrong': ['stdnum.de.stnr', 'stdnum.li.peid'],
            'zero': ['stdnum.co.nit', 'stdnum.damm', 'stdnum.de.stnr',
                     'stdnum.do.cedula', 'stdnum.gs1_128', 'stdnum.luhn',
                     'stdnum.no.kontonr', 'stdnum.pt.cc'],
            'short': ['stdnum.de.stnr', 'stdnum.kr.brn', 'stdnum.li.peid'],
            'amex': ['stdnum.dz.nif', 'stdnum.gs1_128', 'stdnum.imei',
                     'stdnum.luhn', 'stdnum.meid', 'stdnum.pt.cc'],
            'visa': ['stdnum.gs1_128', 'stdnum.imei', 'stdnum.isan',
                     'stdnum.iso7064.mod_11_10', 'stdnum.luhn', 'stdnum.pt.cc'],
            'hundred': ['stdnum.damm', 'stdnum.isan',
                        'stdnum.iso7064.mod_37_36', 'stdnum.luhn',
                        'stdnum.pt.cc'],
        }
        names = [info.name for info in pkgutil.walk_packages(stdnum.__path__, 'stdnum.')]
        self.assertEqual(len(names), 337)
        found = {key: [] for key in probes}
        failed = []
        for name in names:
            try:
                module = __import__(name, fromlist=['validate'])
            except Exception:
                failed.append(name)
                continue
            validate = getattr(module, 'validate', None)
            if validate is None:
                continue
            for key, probe in probes.items():
                try:
                    validate(probe)
                except Exception:
                    continue
                found[key].append(name)
        self.assertEqual(failed, [])
        for key in probes:
            with self.subTest(live=key):
                self.assertEqual(sorted(found[key]), expected[key])
        acceptors = set()
        for values in found.values():
            acceptors.update(values)
        self.assertEqual(len(acceptors), 17)
        self.assertEqual(
            len([p for p in probes if 'stdnum.de.stnr' in found[p]]), 4)
        self.assertEqual(
            len([p for p in probes if 'stdnum.li.peid' in found[p]]), 3)
        self.assertEqual(
            len([p for p in probes if 'stdnum.pt.cc' in found[p]]), 5)

    def test_cli(self):
        cmd_version = [sys.executable, '-m', 'luhn_validation_claim_audit', '--version']
        result = subprocess.run(cmd_version, cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), '0.1.0')
        result = subprocess.run(
            [sys.executable, '-m', 'luhn_validation_claim_audit', 'audit', '/nonexistent-path-xyz'],
            cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'README.md').write_text('validate luhn')
            cmd = [sys.executable, '-m', 'luhn_validation_claim_audit', 'audit', str(root), '--json']
            result = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            data = json.loads(result.stdout)
            self.assertEqual(data['findings'][0]['id'], 'documented-luhn-validation-claim-false')
            self.assertEqual(data['findings'][0]['severity'], 'HIGH')
            self.assertFalse(data['production_evidence'])
            result = subprocess.run(cmd + ['--ignore', 'README.md'], cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['findings'], [])
            (root / 'docs').mkdir()
            (root / 'docs' / 'guide.md').write_text('validate luhn')
            result = subprocess.run(cmd + ['--ignore', 'README.md'], cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            result = subprocess.run(
                cmd + ['--ignore', 'README.md', '--ignore', 'docs'],
                cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            (root / 'docs' / 'guide.md').unlink()
            (root / 'README.md').write_text('no luhn validation')
            (root / 'app.py').write_text('import luhn\nluhn.verify(x)')
            result = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            data = json.loads(result.stdout)
            self.assertEqual(data['findings'][0]['id'], 'documented-no-luhn-validation-claim-false')
            self.assertEqual(data['findings'][0]['severity'], 'HIGH')
            self.assertTrue(data['production_evidence'])
            (root / 'app.py').unlink()
            (root / 'tests').mkdir()
            (root / 'tests' / 'test_app.py').write_text('import luhn\nluhn.verify(x)')
            (root / 'README.md').write_text('validate luhn')
            result = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            data = json.loads(result.stdout)
            self.assertEqual(data['findings'][0]['id'], 'documented-luhn-validation-claim-false')
            self.assertEqual(data['findings'][0]['severity'], 'MEDIUM')
            self.assertTrue(data['test_evidence'])
            result = subprocess.run(cmd + ['--fail-on', 'medium'], cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            (root / 'tests' / 'test_app.py').unlink()
            for text, want_id in [
                ('documented luhn validation claim false', 'documented-luhn-validation-claim-false'),
                ('luhn validation claim audit', 'documented-luhn-validation-claim-false'),
            ]:
                (root / 'README.md').write_text(text)
                result = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(json.loads(result.stdout)['findings'][0]['id'], want_id)
            (root / 'README.md').write_text('documented no luhn validation claim false')
            result = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['findings'], [])
        readme = (ROOT / 'README.md').read_text()
        self.assertEqual(claims(prose(readme)), (False, False))
        self.assertNotIn('luhn-validation-claim-audit', prose(readme))
        self.assertNotIn('documented-luhn-validation-claim-false', prose(readme))
        self.assertNotIn('documented-no-luhn-validation-claim-false', prose(readme))
        self.assertEqual(readme.splitlines()[0], '# Check-digit claim audit')
        self.assertNotIn('the phrase', readme.lower())
        self.assertNotIn('a tool that', readme.lower())
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'repo'
            shutil.copytree(
                ROOT, copy,
                ignore=shutil.ignore_patterns(
                    '.build-venv', '.wheel-check', '.sdist-check', 'dist',
                    '*.egg-info', '__pycache__', '.git'),
            )
            self.assertEqual(audit(str(copy))['findings'], [])
