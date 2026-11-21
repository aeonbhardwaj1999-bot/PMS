from fastapi import HTTPException, status


class NotImplementedFeature(HTTPException):
    """Raised by endpoints whose contract is defined but whose logic is still pending.

    The frontend already calls these endpoints and shows a "not available yet"
    notice when it receives a 501, so implementing the endpoint is enough to
    light the feature up in the UI.
    """

    def __init__(self, feature_id: str, message: str):
        super().__init__(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail={"code": "NOT_IMPLEMENTED", "feature": feature_id, "message": message},
        )


def not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} not found")


def bad_request(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)


def conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def forbidden(message: str = "You do not have permission to perform this action") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)
