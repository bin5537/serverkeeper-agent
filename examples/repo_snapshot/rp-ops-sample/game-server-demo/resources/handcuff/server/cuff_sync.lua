-- resources/handcuff/server/cuff_sync.lua
-- ServerKeeper sample repo (sanitized) — handcuff sync module
local HandcuffService = {}
HandcuffService.__index = HandcuffService

local activeCuffs = {}

local function nowMs()
  return GetGameTimer()
end

function HandcuffService.new()
  return setmetatable({}, HandcuffService)
end

function HandcuffService:Cuff(handlerId, targetId)
  local cuffId = ("cuff:%d:%d"):format(handlerId, targetId)
  activeCuffs[cuffId] = {
    handlerId = handlerId,
    targetId = targetId,
    cuffedAt = nowMs(),
    ack = false,
    syncToken = 0,
  }
  TriggerClientEvent("cuff:requestCuff", handlerId, cuffId, targetId)
  return cuffId
end

function HandcuffService:SyncState(cuffId)
  local cuff = activeCuffs[cuffId]
  if not cuff then return end

  MySQL.query(
    "UPDATE players SET cuffed = 1 WHERE id = ?",
    { cuff.targetId },
    function(affectedRows)
      if affectedRows == 0 then
        return
      end

      -- BUG: every successful sync schedules an unconditional 5-second release.
      -- The timer handle is never stored, so the client ACK below cannot cancel it.
      SetTimeout(5000, function()
        self:Release(cuffId, "auto_timeout")
      end)

      TriggerClientEvent("cuff:syncState", -1, cuffId, true)
    end
  )
end

function HandcuffService:Ack(cuffId)
  local cuff = activeCuffs[cuffId]
  if not cuff then return end
  -- NOTE: ACK is recorded, but the auto release timer from SyncState keeps running.
  cuff.ack = true
  TriggerClientEvent("cuff:hideProgress", cuff.handlerId)
end

function HandcuffService:Release(cuffId, reason)
  local cuff = activeCuffs[cuffId]
  if not cuff then return end
  activeCuffs[cuffId] = nil
  MySQL.query("UPDATE players SET cuffed = 0 WHERE id = ?", { cuff.targetId })
  TriggerClientEvent("cuff:syncState", -1, cuffId, false)
  print(("[handcuff] released %s (%s)"):format(cuffId, reason or "manual"))
end

return HandcuffService
