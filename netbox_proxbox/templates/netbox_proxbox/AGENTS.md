# Template Guide

Templates inherit NetBox layout, permission, accessibility, and escaping
conventions. Do not render plaintext secrets or internal deployment details.
Operational controls must be hidden or disabled when the user lacks the exact
permission, while server-side views enforce the same permission independently.

Links opened in a new tab use `rel="noopener noreferrer"`. Interactive behavior
must tolerate missing optional data and must not weaken server-side validation.
Add template-rendering or source-contract coverage for new controls and states.
The connection-authority panel displays the remote NetBox token identity so an
operator can explicitly reapprove it after upgrade, but it must never render a
token secret.
The panel's initial badge, status, and target come from
`services.connection_authority.connection_approval_context()`. Every detail view
that includes the panel must add that context, or a stored approval is displayed
as not reviewed after each reload.
