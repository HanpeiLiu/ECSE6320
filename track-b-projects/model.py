"""Generate synthetic decode traffic and replay it through two memory tiers."""

from collections import Counter, deque
from dataclasses import dataclass
from random import Random


TIERS = ("hbm", "remote")
NS_PER_US = 1_000


@dataclass(frozen=True)
class Request:
    session: int
    turn: int
    token: int
    offset_ns: int
    tier: str
    operation: str
    size_bytes: int


@dataclass(frozen=True)
class Tier:
    bandwidth_gb_s: int
    latency_ns: int

    def __post_init__(self):
        if self.bandwidth_gb_s <= 0 or self.latency_ns < 0:
            raise ValueError("Tier bandwidth must be positive and latency nonnegative")


@dataclass(frozen=True)
class Timing:
    request: Request
    arrival_ns: int
    start_ns: int
    transfer_end_ns: int
    completion_ns: int
    waiting_requests: int


def generate_workload(config, count, seed):
    """Build per-session traffic once so phase comparisons share exact requests."""
    rng = Random(seed)
    kv_bytes = (
        2 * config["layers"] * config["kv_heads"] *
        config["head_dim"] * config["element_bytes"]
    )
    period = config["period_us"] * NS_PER_US
    interval = config["token_interval_us"] * NS_PER_US
    issue_span = config["read_issue_span_us"] * NS_PER_US
    chunk_size = config["chunk_bytes"]
    remote_percent = config["remote_kv_percent"]
    if not (0 < issue_span < interval and chunk_size > 0 and 0 < remote_percent < 100):
        raise ValueError("Require positive chunks, read span below token interval, and two tiers")

    workload = []
    for session in range(count):
        context = rng.randint(*config["context_tokens"])
        for turn in range(config["rounds"]):
            if turn:
                context += rng.randint(*config["tool_output_tokens"])
            for token in range(rng.randint(*config["decode_tokens"])):
                offset = turn * period + token * interval
                remote_tokens = context * remote_percent // 100
                read_bytes = ((context - remote_tokens) * kv_bytes, remote_tokens * kv_bytes)
                for tier, total in zip(TIERS, read_bytes):
                    chunks = (total + chunk_size - 1) // chunk_size
                    for chunk in range(chunks):
                        size = min(chunk_size, total - chunk * chunk_size)
                        issue = offset + (chunk * issue_span // chunks)
                        workload.append(Request(session, turn, token, issue, tier, "read", size))
                new_remote_tokens = (context + 1) * remote_percent // 100
                write_tier = "remote" if new_remote_tokens > remote_tokens else "hbm"
                workload.append(
                    Request(session, turn, token, offset + issue_span, write_tier, "write", kv_bytes)
                )
                context += 1
    return workload


def schedule(workload, count, seed, width_us, period_us):
    """Randomize sessions across equal strata, then scale the same phases."""
    if not workload or count < 1 or width_us < 0 or period_us <= 0:
        raise ValueError("Require a nonempty workload and valid phase parameters")
    rng = Random(seed ^ 0x5EED)
    strata = list(range(count))
    rng.shuffle(strata)
    width_ns = width_us * NS_PER_US
    period_ns = period_us * NS_PER_US
    phases = [int((stratum + rng.random()) * width_ns / count) for stratum in strata]
    arrivals = [(request.offset_ns + phases[request.session], request) for request in workload]
    if any(arrival >= (request.turn + 1) * period_ns for arrival, request in arrivals):
        raise ValueError("Phase width plus active decode must fit within each period")
    return sorted(arrivals, key=lambda entry: entry[0])


def replay(arrivals, tiers):
    """Serialize payload on each tier while propagation latency can overlap."""
    next_free = {name: 0 for name in tiers}
    pending_starts = {name: deque() for name in tiers}
    previous_arrival = -1
    for arrival, request in arrivals:
        if arrival < 0 or arrival < previous_arrival or request.size_bytes <= 0:
            raise ValueError("Replay requires ordered, nonnegative arrivals and positive requests")
        previous_arrival = arrival
        tier = tiers[request.tier]
        waiting = pending_starts[request.tier]
        while waiting and waiting[0] <= arrival:
            waiting.popleft()
        start = max(arrival, next_free[request.tier])
        size = request.size_bytes
        transfer = (size + tier.bandwidth_gb_s - 1) // tier.bandwidth_gb_s
        end = start + transfer
        next_free[request.tier] = end
        if start > arrival:
            waiting.append(start)
        yield Timing(request, arrival, start, end, end + tier.latency_ns, len(waiting))


def nearest_rank(values, percentile):
    ordered = sorted(values)
    index = (percentile * len(ordered) + 99) // 100 - 1
    return ordered[index] if ordered else 0


def metrics(timings, tier, horizon_ns, bin_ns):
    records = [record for record in timings if record.request.tier == tier]
    total_bytes = sum(record.request.size_bytes for record in records)
    delivered = sum(record.request.size_bytes for record in records
                    if record.completion_ns <= horizon_ns)
    busy_ns = sum(min(record.transfer_end_ns, horizon_ns) - min(record.start_ns, horizon_ns)
                  for record in records)
    bins = Counter()
    reads_by_token = Counter()
    outstanding = deque()
    peak_outstanding = 0
    for record in records:
        request = record.request
        bins[record.arrival_ns // bin_ns] += record.request.size_bytes
        if request.operation == "read":
            reads_by_token[request.session, request.turn, request.token] += request.size_bytes
        while outstanding and outstanding[0] <= record.arrival_ns:
            outstanding.popleft()
        outstanding.append(record.completion_ns)
        peak_outstanding = max(peak_outstanding, len(outstanding))
    previous_reads = {}
    prefix_reread = 0
    for (session, _, _), size in reads_by_token.items():
        prefix_reread += min(previous_reads.get(session, 0), size)
        previous_reads[session] = size
    read_bytes = sum(reads_by_token.values())
    departure = max((record.completion_ns for record in records), default=0)
    latencies = [record.completion_ns - record.arrival_ns for record in records]
    return {
        "requests": len(records),
        "read_bytes": read_bytes,
        "write_bytes": total_bytes - read_bytes,
        "prefix_reread_bytes": prefix_reread,
        "offered_gb_s": total_bytes / horizon_ns,
        "delivered_gb_s": delivered / horizon_ns,
        "peak_arrival_gb_s": max(bins.values(), default=0) / bin_ns,
        "busy_percent": 100 * busy_ns / horizon_ns,
        "p50_us": nearest_rank(latencies, 50) / NS_PER_US,
        "p95_us": nearest_rank(latencies, 95) / NS_PER_US,
        "p99_us": nearest_rank(latencies, 99) / NS_PER_US,
        "queue_peak_requests": max((record.waiting_requests for record in records), default=0),
        "outstanding_peak_requests": peak_outstanding,
        "uncompleted_bytes": total_bytes - delivered,
        "drain_us": max(0, departure - horizon_ns) / NS_PER_US,
    }
