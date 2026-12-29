"""Procédure de test numéroté (voir AGENTS.md) :

    python3 tests/run_numbered.py            # toute la suite
    python3 tests/run_numbered.py tests.test_board.TestRouterComplexity

Chaque test reçoit un numéro STABLE T001, T002, ... (ordre alphabétique de
l'id unittest `module.Classe.test`), affiché avec son résultat à l'exécution :

    T007  OK       tests.test_board.TestStatePersistence.test_save_load_roundtrip  (0.03s)
    T012  FAIL     tests.test_board.TestRouterComplexity.test_maze_single_passage   (1.20s)

Résumé en fin de run : total / OK / FAIL / ERROR / SKIP + liste des T### en échec.
"""

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)


def flatten(suite):
    out = []
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            out.extend(flatten(t))
        else:
            out.append(t)
    return out


class NumberedResult(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.numbers = {}
        self.times = {}

    def startTest(self, test):
        super().startTest(test)
        self._t0 = time.time()

    def _num(self, test):
        if test.id() not in self.numbers:
            self.numbers[test.id()] = len(self.numbers) + 1
        return self.numbers[test.id()]

    def _line(self, test, status):
        n = self._num(test)
        dt = time.time() - getattr(self, "_t0", time.time())
        self.stream.write("T%03d  %-8s %s  (%.2fs)\n" % (n, status, test.id(), dt))
        self.stream.flush()

    def addSuccess(self, test):
        super().addSuccess(test)
        self._line(test, "OK")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._num(test)
        self._line(test, "FAIL")

    def addError(self, test, err):
        super().addError(test, err)
        self._num(test)
        self._line(test, "ERROR")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._line(test, "SKIP")


def main(argv):
    loader = unittest.TestLoader()
    if len(argv) > 1:
        suite = loader.loadTestsFromNames(argv[1:])
    else:
        suite = loader.discover(start_dir=HERE, top_level_dir=HERE)
    tests = sorted(flatten(suite), key=lambda t: t.id())
    ordered = unittest.TestSuite(tests)
    runner = unittest.TextTestRunner(resultclass=NumberedResult, verbosity=0)
    result = runner.run(ordered)
    bad = sorted(result.numbers.get(t.id(), 0) for t, _ in result.failures + result.errors)
    print("\n=== RESUME ===")
    print("total=%d  OK=%d  FAIL=%d  ERROR=%d  SKIP=%d" % (
        result.testsRun, len(result.successes) if hasattr(result, "successes") else result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        len(result.failures), len(result.errors), len(result.skipped)))
    if bad:
        print("en échec : " + ", ".join("T%03d" % n for n in bad))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
