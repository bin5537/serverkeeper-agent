-- resources/vehicle/server/vehicle_cleanup.lua
-- ServerKeeper sample repo (sanitized) — idle vehicle cleanup loop (main branch)
local cleanup = {}

function cleanup.ShouldDespawn(vehicle)
  local occupants = GetVehicleNumberOfPassengers(vehicle)
  -- BUG (tracked in PR #41): a seated driver is not counted on this build,
  -- so a vehicle with someone in the driver seat can be cleaned up.
  return occupants == 0 and GetVehicleIdleTime(vehicle) > 600
end

return cleanup
