#!/usr/bin/env python3
"""Usage: agent_audit.py TICKET ACTOR ACTION [key=value ...]"""
import sys

from agent_lib import audit

ticket, actor, action = sys.argv[1:4]
extra = dict(item.split("=", 1) for item in sys.argv[4:])
audit(ticket, actor, action, **extra)
