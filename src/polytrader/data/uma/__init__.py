"""UMA Resolution Intelligence Module.

This module provides intelligence for UMA oracle dispute resolution:
- Dispute monitoring and tracking
- Resolution risk assessment
- Dispute outcome prediction
- Voter behavior analysis
- Trading signal generation around disputed markets
"""

from polytrader.data.uma.models import (
    CoordinationSignal,
    ResolutionRiskAssessment,
    UMADispute,
    UMAVoter,
    VotePrediction,
    VoteRecord,
)

# Import providers
try:
    from polytrader.data.uma.data_provider import (
        DisputeDataProvider,
        SnapshotProvider,
        UMAContractProvider,
    )

    __all__ = [
        "UMADispute",
        "UMAVoter",
        "VoteRecord",
        "VotePrediction",
        "CoordinationSignal",
        "ResolutionRiskAssessment",
        "DisputeDataProvider",
        "SnapshotProvider",
        "UMAContractProvider",
    ]
except ImportError:
    # If web3 dependencies not installed, only export models
    __all__ = [
        "UMADispute",
        "UMAVoter",
        "VoteRecord",
        "VotePrediction",
        "CoordinationSignal",
        "ResolutionRiskAssessment",
    ]
