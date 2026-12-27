# Copyright © 2026 Devin B. Royal. All Rights Reserved.
import unittest
from greeter import greet


class TestGreeter(unittest.TestCase):
    def test_greet(self):
        self.assertEqual(greet('DUKE'), 'Hello, DUKE!')


if __name__ == '__main__':
    unittest.main()
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
