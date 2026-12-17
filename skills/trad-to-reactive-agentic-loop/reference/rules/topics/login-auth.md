## Login & Authentication

> `User_Login` is a server-side action. Calling it from a Reactive ScreenAction is invalid, and the password must not be handled in client logic.

1. **Use the existing action first.** If the module already has the ServerAction `Authentication\DoLogin` (the converter clones it, with `Authentication\DoLogout`, from the Reactive template; see the Common-flow table in `widget-mapping.md`), call it from the Login `ScreenAction` through an `ExecuteServerActionNode`. Create a new `DoLogin_Server` only if `Authentication\DoLogin` is absent.
2. The ServerAction takes `Username` and `Password`, calls `User_Login`, and returns a Boolean plus one generic error text ("Invalid username or password") for both an unknown user and a wrong password. It never logs or returns the password.
3. The Login `ScreenAction`: on success a `DestinationNode`; on failure assign the error text to a `LocalVariable`. Do not build the post-login destination from a URL parameter without checking that it is an internal screen.

