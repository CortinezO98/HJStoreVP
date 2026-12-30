"""Regression tests for bounded post-sale transaction retries."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError, OperationalError

from app.api.v1.endpoints import post_sale
from app.models.models import UserRole


def _conflict(code):
    return OperationalError(None, None, Exception(code))


class TestPostSaleTransactionRetry(TestCase):
    def setUp(self):
        self.db = Mock()
        self.actor = SimpleNamespace(
            id=42, active=True, deleted=False, role=UserRole.SUPER_ADMIN,
        )
        self.case = object()
        self.serializer = patch.object(post_sale, "_serialize", return_value=self.case)
        self.serializer.start()
        self.addCleanup(self.serializer.stop)

    def write(self, action, **kwargs):
        return post_sale._write_post_sale(self.db, action, actor=self.actor, **kwargs)

    def test_snapshot_and_lock_conflicts_retry_before_commit(self):
        for code in (1020, 1205, 1213):
            with self.subTest(code=code):
                self.db.reset_mock()
                action = Mock(side_effect=[_conflict(code), self.case])
                self.assertIs(self.write(action, admin=True), self.case)
                self.assertEqual(action.call_count, 2)
                self.db.rollback.assert_called_once()
                self.db.commit.assert_called_once()
                self.db.refresh.assert_called_once_with(self.case)

    def test_flush_conflict_replays_whole_action(self):
        action = Mock(return_value=self.case)
        self.db.flush.side_effect = [_conflict(1020), None]
        self.assertIs(self.write(action), self.case)
        self.assertEqual(action.call_count, 2)
        self.db.rollback.assert_called_once()
        self.db.commit.assert_called_once()

    def test_exhaustion_is_503_and_does_not_commit(self):
        action = Mock(side_effect=_conflict(1020))
        with self.assertRaises(HTTPException) as caught:
            self.write(action)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.headers["Retry-After"], "1")
        self.assertEqual(action.call_count, 3)
        self.assertEqual(self.db.rollback.call_count, 3)
        self.db.commit.assert_not_called()

    def test_commit_conflict_is_never_replayed(self):
        action = Mock(return_value=self.case)
        self.db.commit.side_effect = _conflict(1020)
        with self.assertRaises(HTTPException) as caught:
            self.write(action)
        self.assertEqual(caught.exception.status_code, 503)
        action.assert_called_once()
        self.db.commit.assert_called_once()
        self.db.refresh.assert_not_called()

    def test_refresh_failure_does_not_replay_committed_action(self):
        action = Mock(return_value=self.case)
        self.db.refresh.side_effect = _conflict(1020)
        with self.assertRaises(OperationalError):
            self.write(action)
        action.assert_called_once()
        self.db.commit.assert_called_once()

    def test_unknown_database_error_is_not_retried(self):
        action = Mock(side_effect=_conflict(2013))
        with self.assertRaises(OperationalError):
            self.write(action)
        action.assert_called_once()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_admin_role_rechecked_before_retry(self):
        action = Mock(side_effect=_conflict(1020))
        self.db.rollback.side_effect = lambda: setattr(
            self.actor, "role", UserRole.CUSTOMER,
        )
        with self.assertRaises(HTTPException) as caught:
            self.write(action, admin=True)
        self.assertEqual(caught.exception.status_code, 403)
        action.assert_called_once()
        self.db.commit.assert_not_called()

    def test_duplicate_reference_is_409_without_replay(self):
        action = Mock(side_effect=IntegrityError(None, None, Exception(1062)))
        self.db.query.return_value.filter.return_value.first.return_value = (1,)
        with self.assertRaises(HTTPException) as caught:
            self.write(action, refund_reference="SYNTHETIC-REFERENCE")
        self.assertEqual(caught.exception.status_code, 409)
        self.db.rollback.assert_called_once()
        action.assert_called_once()
        self.db.commit.assert_not_called()

    def test_create_rate_limit_charged_once_despite_db_retry(self):
        with patch.object(post_sale, "hit_rate_limit") as limiter, patch.object(
            post_sale, "_create_case", side_effect=[_conflict(1020), self.case],
        ) as action:
            result = post_sale.create_case(
                data=object(), request=object(), db=self.db, user=self.actor,
            )
        self.assertIs(result, self.case)
        limiter.assert_called_once()
        self.assertEqual(action.call_count, 2)
        self.db.commit.assert_called_once()
