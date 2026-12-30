# Test Plan

## Current verification status

An automated test suite is not included in this repository. No automated test results are claimed. Run the following manual checks before treating the project as release accepted.

## Manual acceptance checklist

1. Sign in with the configured administrator account and confirm role-specific navigation.
2. Create Employee and Approver accounts and verify each can only access its role's pages.
3. Create two overlapping requests for the same room and confirm the second is blocked.
4. Create back-to-back requests and confirm both are allowed.
5. Approve and reject pending requests; confirm employees see updated status.
6. Restart the app and confirm rooms and bookings remain.
7. Verify invalid dates, past times, capacity values and missing CSRF tokens are rejected with a clear response.

Record date, environment, checks completed, defects and outcomes here. Do not report planned checks as completed checks.
