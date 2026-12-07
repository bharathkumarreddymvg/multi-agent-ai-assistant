# Quick environment inspection (does not change anything)
Write-Host "Python:"; py -3.10 --version 2>$null; python --version
Write-Host "Node:";   node --version; npm --version
Write-Host "Ollama:"; ollama --version; ollama list
Write-Host "Postgres client:"; psql --version
Write-Host "Redis (Memurai/WSL/Docker) responds?"; try { (Test-NetConnection localhost -Port 6379).TcpTestSucceeded } catch { "check failed" }
Write-Host "Postgres port 5432 open?"; try { (Test-NetConnection localhost -Port 5432).TcpTestSucceeded } catch { "check failed" }
