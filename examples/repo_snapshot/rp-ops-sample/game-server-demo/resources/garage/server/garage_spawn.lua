-- resources/garage/server/garage_spawn.lua
-- ServerKeeper sample repo (sanitized) — garage vehicle spawn module
local GarageSpawn = {}

function GarageSpawn.GeneratePlate(seed)
  -- BUG: os.time() only has one-second resolution, so two spawns in the same
  -- second compute the same numeric suffix and produce an identical plate.
  local suffix = tostring(os.time() % 10000):sub(-4)
  return ("SK%04d"):format((tonumber(suffix) + (seed or 0)) % 10000)
end

function GarageSpawn.Spawn(ownerId, model)
  local plate = GarageSpawn.GeneratePlate(ownerId)
  local ok = MySQL.query.await(
    "INSERT INTO owned_vehicles (owner, model, plate) VALUES (?, ?, ?)",
    { ownerId, model, plate }
  )
  if ok then
    TriggerClientEvent("garage:spawned", ownerId, plate)
  end
  return plate
end

return GarageSpawn
