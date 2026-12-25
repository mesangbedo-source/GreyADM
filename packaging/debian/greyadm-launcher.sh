#!/bin/bash
export PYTHONPATH=/usr/lib/greyadm:$PYTHONPATH
exec /usr/bin/python3 -m greyadm "$@"
