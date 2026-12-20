"""Trusted host adapters. No project plugins, host detection, shell or network calls."""
from dataclasses import dataclass
from typing import Callable
import json


@dataclass(frozen=True)
class Role:
    task: str
    sections: tuple


PUBLIC = ('title', 'goal', 'criteria', 'plan', 'targets', 'relations')
ROLES = {
    'goldfish': Role('Restate the design in your own words. Identify unstated assumptions, '
                     'undefined behavior, ambiguous terms and missing edge cases. Use only this design.', PUBLIC),
    'intent': Role('Compare every original requirement and decision with the design. '
                   'Identify omissions or contradictions even when the design is clear.',
                   PUBLIC + ('requirements', 'decisions', 'background')),
    'architecture': Role('Challenge component boundaries, failure modes and unnecessary complexity. '
                         'Propose a simpler alternative where justified.', PUBLIC),
    'regression': Role('Trace compatibility risks, changes to expected calls and missing failure-path tests.', PUBLIC),
    'test-coverage': Role('Find missing positive, negative and boundary tests for each criterion.', PUBLIC),
    'consistency': Role('Compare requirements and decisions with targets, relations and criteria. Flag contradictions.',
                        PUBLIC + ('requirements','decisions')),
    'readiness': Role('Check the plan against expected symbols, dependencies, tests, ordering '
                      'and recovery steps. Identify what prevents implementation.', PUBLIC),
}


def encode(message):
    return json.dumps(message, sort_keys=True, ensure_ascii=False)


def codex(message):
    return {'tool':'spawn_agent', 'arguments':{'task_name':'atlas_' + message['role'],
            'fork_turns':'none', 'message':encode(message)}}


def claude(message):
    return {'tool':'Agent','arguments':{'subagent_type':'general-purpose',
            'description':'Review the enclosed design', 'prompt':encode(message)}}


def manual(message):
    return {'tool':'fresh_session', 'prompt':encode(message)}


@dataclass(frozen=True)
class Host:
    instruction: str
    render: Callable = manual


HOSTS = {
    'generic': Host('Open a clean conversation with no inherited history, tools or project memory.'),
    'codex': Host('Use a new child without inherited turns. If isolation is unavailable, stop.', codex),
    'claude': Host('Start a new Agent without resuming or forwarding earlier messages.', claude),
    'antigravity': Host('Start an isolated invoke_subagent task with just the prompt.'),
    'hermes': Host('Use a fresh Hermes session without shared memory or injected project context.'),
    'opencode': Host('Use a new read-only OpenCode session without project or parent context.'),
    'gemini': Host('Start a fresh Gemini session with tools and workspace memory disabled.'),
}


def handoff(message, harness):
    host = HOSTS[harness]
    return dict(harness=harness, dispatched=False, isolation_verified=False,
                operator=host.instruction + ' Send only the enclosed task. If a fresh session cannot be '
                'provided, leave the review pending. Use a unique session ID for each reviewer.',
                dispatch=host.render(message))


def dispatch(message, harness, transport):
    """Optional host SDK entry point. The trusted caller owns permissions and actual isolation."""
    from design_review import check_response
    packet = handoff(message, harness)
    reply = transport(packet['dispatch'])
    check_response(message, reply)
    return reply


def run_pending(doc, harness, transport, *, roles, retries=0, max_sessions=None, max_bytes=None):
    """Review only the caller's explicitly authorized roles, returning an updated copy.

    transport(dispatch) -> {session, fresh, response}. One call per fresh session.
    The host enforces isolation and deadlines. No automatic execution from the CLI.
    """
    from copy import deepcopy
    from design_review import request, status, record, check_response
    from design_spec import validate, exact, need, references, plain

    current = deepcopy(doc)
    validate(current, current['project'], ROLES)
    state = status(current)
    references(roles, state['pending'])
    # A callback must not expand the caller's authorization by mutating the
    # input list after dispatch has started.
    roles = tuple(roles)
    need(harness in HOSTS and type(retries) is int and 0 <= retries <= 1, 'unknown host or invalid retry limit')
    for cap in (max_sessions,max_bytes):
        need(cap is None or type(cap) is int and cap>=0, 'invalid review budget')
    attempts = {}
    spent = sessions = 0
    used = {v['session'] for v in current['reports'].values()}
    for role in roles:
        task = request(current, role)
        for attempt in range(1, retries + 2):
            dispatch=handoff(deepcopy(task), harness)['dispatch']
            size=len(encode(dispatch).encode())
            if ((max_sessions is not None and sessions>=max_sessions)
                or (max_bytes is not None and spent+size>max_bytes)):
                break
            spent+=size
            sessions+=1
            attempts[role] = attempt
            try:
                receipt = transport(dispatch)
                # Even a malformed or unsuccessful receipt can identify a
                # session that has already seen a task. Never reuse it on retry.
                need(isinstance(receipt, dict), 'expected session receipt')
                session = plain(receipt.get('session'),128)
                need(session not in used, 'reused review session')
                used.add(session)
                exact(receipt, ('session', 'fresh', 'response'))
                need(receipt['fresh'] is True, 'missing fresh session')
                check_response(task,receipt['response'])
                candidate = record(current,deepcopy(receipt['response']),session,harness)
                validate(candidate,current['project'],ROLES)
                status(candidate)
            except (ValueError, KeyError, TypeError, OSError, RuntimeError):
                # Do not log raw transport errors or pass failed output to the next reviewer.
                continue
            current = candidate
            break
    result = status(current)
    return dict(spec=current, status=result, attempts=attempts, sessions=sessions, bytes=spent,
                incomplete=[r for r in roles if r in result['pending']])
