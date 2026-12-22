#!/bin/sh
# Stands in front of rg and fd (which Pi's grep and find run): searches ignored files too, so that
# a .gitignore or .ignore file in the codebase cannot hide code from the auditor.
exec "/usr/bin/$(basename "$0")" --no-ignore "$@"
