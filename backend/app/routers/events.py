from fastapi import APIRouter, Depends, Request, Response

from app.auth import User, get_current_user
from app.rate_limit import enforce_events_rate_limit
from app.schemas import AnalyticsEventsRequest, AnalyticsEventsResponse

router = APIRouter(prefix="/v1", tags=["events"])


@router.post("/events", response_model=AnalyticsEventsResponse, status_code=202)
def ingest_events(
    body: AnalyticsEventsRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
) -> AnalyticsEventsResponse:
    enforce_events_rate_limit(user)
    payload = []
    for event in body.resolved_events():
        client_ts = event.client_ts.isoformat() if event.client_ts is not None else None
        payload.append(
            {
                "event_id": event.event_id,
                "event_name": event.event_name.value,
                "session_id": event.session_id,
                "properties": event.properties,
                "client_ts": client_ts,
            }
        )
    accepted, duplicates = request.app.state.db.insert_events(user.id, payload)
    response.status_code = 202
    return AnalyticsEventsResponse(accepted=accepted, duplicates=duplicates)
