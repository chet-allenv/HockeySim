"""Independent integration of worker cancellation with durable AI children."""
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select

from app.models import AIUsageRecord, WorkflowJob
from app.schemas.jobs import GenerationJobRequest
from app.services.workflows import WorkflowService
from test_founding_review import founding_proposal
from test_optional_ai import FakeProvider


def test_founding_worker_cancels_after_first_provider_result_and_resumes_only_remaining(client, league, founding_proposal):
    _, content = founding_proposal
    client.app.state.settings.openai_api_key = SecretStr("synthetic-not-a-key")
    client.app.state.settings.ai_model = "synthetic-model"
    service = WorkflowService(client.app.state.session_factory, client.app.state.settings)
    job = service.create_generation(league["id"], GenerationJobRequest(expected_season=1, request_key=uuid4()))

    class CancelOnceProvider(FakeProvider):
        def generate(self, instructions, context, settings):
            result = super().generate(instructions, context, settings)
            if self.calls == 1:
                # This write succeeds because the provider call owns no SQLite
                # write transaction. Cancellation is observed after persistence.
                service.cancel(league["id"], job.id)
            return result

    provider = CancelOnceProvider(content)
    service.provider = provider
    service.run(job.id)
    with service.factory() as session:
        cancelled = session.get(WorkflowJob, job.id)
        assert cancelled.status == "cancelled"
        parent = session.scalar(select(AIUsageRecord).where(AIUsageRecord.model == "coordinator"))
        assert parent.result["completed"] == 1
        assert parent.result["cancelled_at_boundary"] is True
    assert provider.calls == 1
    service.resume(league["id"], job.id)
    service.run(job.id)
    with service.factory() as session:
        complete = session.get(WorkflowJob, job.id)
        assert complete.status == "complete"
        assert complete.result["usage_id"] == parent.id
    assert provider.calls == 16
