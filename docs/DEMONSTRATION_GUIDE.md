# Local college demonstration

Run the protected loopback profile on port **8019**. Open both tabs on that same origin. The demo database isolates changes from the 200,000 operational records. [Startup](DEPLOYMENT_GUIDE.md#install-the-ordinary-local-profiles)

1. Open [the landing page](http://127.0.0.1:8019/). Select Citizen and open Government in a second tab. Both open directly.
2. To verify the original native scenario below, select **Offline pilot routing** when online providers are enabled. Choose **Illinois → Chicago → North/Clybourn → Quincy**, with departure **2026-12-09 12:00**. The verified case normally gives two genuine routes with **10** and **14** historical observations. Switch the selected route, inspect markers and the severity chart, and toggle a class.
3. Start navigation, pause, resume and stop. Show the measured route, simulated movement and historical advisories. The warnings describe observations near the route.
4. In Government choose Chicago and select **Load City**. Show Density, Severity and Combined, then zoom in and inspect an aggregate cell. For nonpilot coverage choose **Florida → Miami**, which has **3,100** verified observations.
5. Back in Chicago, open Dataset Management and create a demo accident with **latitude 41.8928325**, **longitude −87.6501359**, recorded severity **S3**, and description `B.Tech evaluation demo`. Save. These verified coordinates are inside both original route corridors. Chicago totals move from **3,037 → 3,038**, and the open Citizen routes move from **10 / 14 → 11 / 15**. Existing user demo changes can shift the absolute counts.
6. Edit the record to **S2**. The totals stay fixed while the class counts and visible marker change. Move it to **latitude 41.9109035**, **longitude −87.6495013** to remove it from Route 1 while retaining Route 2's contribution. Expect **10 / 15** with the unchanged baseline.
7. Select Delete and confirm. The active totals return to **3,037** and **10 / 14**. Explain the retained soft-deleted row, the append-only audit and the committed dataset revision.
8. Inspect the location catalogue and explain that only validated active places appear in Citizen. The verification created, snapped, renamed and deactivated an isolated Chicago catalogue entry without restarting either portal.
9. Edit an imported accident, choose a temporary recorded severity, and expand **Optional severity prediction**. Request a prediction from its original imported source inputs. Show the model version, weighted decision and saved recorded value. Verify the recorded field keeps the operator's selection, then close the dialog without saving the temporary change.
10. Explain the independent MySQL stores for active observations and fitted history. Show why a new accident updates maps and route evidence while the same prediction input keeps the same result.

[Measured Chicago scenarios](PHASE_5_VERIFICATION.json) · [Visual walkthrough](browser-verification/phase-5/)

## Online demonstration

Enable the approved providers with the deployment settings. In Citizen choose **California → San Francisco**, search **San Francisco Ferry Building** and **San Francisco City Hall** separately, assign each to its endpoint, and select **Find routes**. Confirm the route note names OSRM and explains its departure and traffic limits. Inspect both route cards if both return. Use a documented Chicago OSRM geometry or select the explicit offline mode for the native CRUD coordinates above. [Provider configuration](DEPLOYMENT_GUIDE.md#online-provider-configuration) · [Verified routes and geometry-dependent evidence](ROUTING_MAPPING_RESTORATION_REPORT.md)
