local AnalysisClient = {}

local HttpService = game:GetService("HttpService")

-- Convert scripts into a JSON here.
function AnalysisClient.toJSON(scripts, mode, plan)
    return HttpService:JSONEncode({scripts = scripts, mode = mode or "scripts", plan = plan})
end

-- Removes scans from backend using the ID.
local function removeScan(scanId)
    local response = HttpService:RequestAsync({
        Url = "http://127.0.0.1:5000/scan/" .. scanId,
        Method = "DELETE"
    })

    if not response.Success then
        error("Could not remove scan: " .. response.StatusCode)
    end
end

-- Queue cancellation so it cannot race with a polling request or cleanup.
function AnalysisClient.cancelScan(scan)
    scan.cancelRequested = true
    scan.cancelError = nil
end

local function cancelRequest(scanId)
    local response = HttpService:RequestAsync({
        Url = "http://127.0.0.1:5000/scan/" .. scanId .. "/cancel",
        Method = "POST"
    })
    if response.StatusCode == 409 then
        return false -- Already finished; retrieve the result normally.
    end
    if not response.Success then
        error("Could not cancel scan: " .. response.StatusCode)
    end
    local removed, cleanupError = pcall(removeScan, scanId)
    if not removed then
        warn(cleanupError)
    end
    return true
end

-- Send the JSON into the backend for findings from AI.
function AnalysisClient.getFindings(json, scan)
    scan = scan or {}

    local response
    local waitingSince = os.clock()
    repeat
        if scan.cancelRequested then
            return nil, "cancelled"
        end
    -- Make a request to get the report.
        response = HttpService:RequestAsync({
        Url = "http://127.0.0.1:5000/scan",
        Method = "POST",
        Headers = {
            ["Content-Type"] = "application/json"
        },
        Body = json
    })

        if response.StatusCode ~= 409 or not scan.waitForSlot then
            break
        end
        if os.clock() - waitingSince >= 15 then
            break
        end
        task.wait(0.5)
    until false

    if not response.Success then
        error("Could not start scan: " .. response.StatusCode .. " " .. response.Body)
    end

    local data = HttpService:JSONDecode(response.Body)
    local scanId = data.scan_id

    if type(scanId) ~= "string" or scanId == "" then
        error("Backend did not return a scan ID.")
    end

    -- Keep track of the response creation duration.
    local startedAt = os.clock()

    -- This does polling for the response to avoid connection time out.
    while true do

        if scan.cancelRequested then
            local ok, cancelled = pcall(cancelRequest, scanId)
            scan.cancelRequested = false
            if ok and cancelled then
                return nil, "cancelled"
            elseif not ok then
                scan.cancelError = tostring(cancelled)
            end
        end

        -- If it is taking too long then error.
        if os.clock() - startedAt >= 600 then
            error("Stopped waiting after 10 minutes. The backend may still be reviewing.")
        end

        task.wait(2)

        -- Send in the scanId to try and get an update.
        local response = HttpService:RequestAsync({
            Url = "http://127.0.0.1:5000/scan/" .. scanId,
            Method = "GET"
        })

        -- Check if the scan went through.
        if not response.Success then
            error("Could not check scan: " .. response.StatusCode)
        end

        -- If the scan went through then decode the response.
        local result = HttpService:JSONDecode(response.Body)

        -- Check the status of the results.
        if result.status == "completed" or result.status == "failed" or result.status == "cancelled" then
            local removed, cleanupError = pcall(removeScan, scanId)

            if not removed then
                warn(cleanupError)
            end

            if result.status == "cancelled" then
                return nil, "cancelled"
            elseif result.status == "completed" then
                return result.report
            else
                error(result.error)
            end

        end

    end

end

return AnalysisClient