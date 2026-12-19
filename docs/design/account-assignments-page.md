# Account and assignment page

Abdullah Faruk Özbek owns this draft for the account part of WBS-2.4.
It follows FR-08, FR-09, FR-12 and UC-02 in the Requirements Specification.
Human review is pending.

The administrator views the authorized assignment tree.
The student tab groups teacher assignments by subject.
The teacher tab shows transfers to another administrator.
The page warns that a teacher transfer leaves students with their current administrator.
Selecting an option shows a separate save button.

Deletion requires confirmation with the account name and the affected materials.
The API checks assignment access and performs the deletion.
After a successful write the page reloads the authorized tree.
If a write response is lost, the page requires a list reload.

The import action adds new accounts and polls its job.
The deployed import service is an integration dependency.
The page does not change the API contract.
