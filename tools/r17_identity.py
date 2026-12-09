"""Explicit country spelling aliases, not fuzzy participant/circuit matching."""
from cloud02_verifier import norm
def country_key(value):
    n=norm(value)
    return {norm('UAE'):norm('United Arab Emirates')}.get(n,n)
