"""Periodic PDFs stay in their dedicated group, including failures."""
import os
import unittest
from unittest.mock import Mock, patch
from telegram_documents import deliver_document


class PeriodicDocumentRoutingTests(unittest.TestCase):
    def test_all_report_categories_use_only_dedicated_group(self):
        for strategy in ('rsi','rsi-pb','pin-bars','bb-pin-bars',None):
            with self.subTest(strategy=strategy), \
                 patch.dict(os.environ,{'TELEGRAM_STOCK_REPORT_CHAT_ID':'-5347004785'}), \
                 patch('telegram_delivery.deliver',return_value='sent') as deliver, \
                 patch('telegram_routing.deliver_routed') as routed:
                store=Mock()
                self.assertEqual(deliver_document(store,'event','report.pdf',strategy,'caption',b'pdf'),'sent')
                self.assertEqual(deliver.call_args.args[2],'-5347004785')
                self.assertEqual(deliver.call_args.args[4],'event')
                routed.assert_not_called()
                store.connect.assert_not_called()

    def test_group_failure_does_not_fall_back(self):
        with patch.dict(os.environ,{'TELEGRAM_STOCK_REPORT_CHAT_ID':'-5347004785'}), \
             patch('telegram_delivery.deliver',side_effect=RuntimeError('retry')), \
             patch('telegram_routing.deliver_routed') as routed:
            with self.assertRaises(RuntimeError):
                deliver_document(Mock(),'event','report.pdf','pin-bars','caption',b'pdf')
            routed.assert_not_called()

    def test_invalid_group_fails_before_transport(self):
        with patch.dict(os.environ,{'TELEGRAM_STOCK_REPORT_CHAT_ID':'invalid'}), \
             patch('telegram_delivery.deliver') as deliver:
            with self.assertRaises(ValueError):
                deliver_document(Mock(),'event','report.pdf','pin-bars','caption',b'pdf')
            deliver.assert_not_called()
