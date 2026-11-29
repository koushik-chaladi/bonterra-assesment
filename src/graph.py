"""Deterministic LangGraph state machine: no model or uncontrolled tool use.

Database updates and idempotency cache happen in ONE execute_atomic graph node.
"""
from __future__ import annotations
from typing import Any, TypedDict
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from .auth import Actor, authorize
from .errors import DomainError, fail, error_result, success
from .schemas import COMMAND_MODELS
from .service import DomainService

class CommandState(TypedDict, total=False):
    action: str
    params: dict[str, Any]
    actor: Actor
    validated: dict[str, Any]
    error: DomainError
    output: dict[str, Any]


def make_graph(service: DomainService):
    def validate(state: CommandState) -> dict:
        try:
            model = COMMAND_MODELS[state['action']].model_validate(state['params'])
            return {'validated': model.model_dump()}
        except (ValidationError, KeyError):
            return {'error': fail('VALIDATION_ERROR', 'Invalid command arguments')}

    def permit(state: CommandState) -> dict:
        try:
            authorize(state['actor'], state['action'])
            return {}
        except DomainError as error:
            return {'error': error}

    def execute_atomic(state: CommandState) -> dict:
        try:
            data = service.execute(state['action'], state['actor'], state['validated'])
            return {'output': success(data)}
        except DomainError as error:
            return {'error': error}

    def format_result(state: CommandState) -> dict:
        if 'error' in state:
            return {'output': error_result(state['error'])}
        return {'output': state['output']}

    def route(state: CommandState) -> str:
        return 'format_result' if 'error' in state else 'next'

    graph = StateGraph(CommandState)
    graph.add_node('validate', validate)
    graph.add_node('authorize', permit)
    graph.add_node('execute_atomic', execute_atomic)
    graph.add_node('format_result', format_result)
    graph.add_edge(START, 'validate')
    graph.add_conditional_edges('validate', route,
                                {'next': 'authorize', 'format_result': 'format_result'})
    graph.add_conditional_edges('authorize', route,
                                {'next': 'execute_atomic', 'format_result': 'format_result'})
    graph.add_edge('execute_atomic', 'format_result')
    graph.add_edge('format_result', END)
    return graph.compile()
