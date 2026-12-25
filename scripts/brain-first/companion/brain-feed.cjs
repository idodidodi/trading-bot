'use strict';
// The Linux service owns the threshold. Only safe typed literals reach Python.
function script(channel,since=0){
 const value=process.env.COMPANION_BRAIN_MIN_SCORE;
 if(!['direct','group','volume'].includes(channel)||!Number.isSafeInteger(since)||since<0||
    !/^(?:[1-9]|10)$/.test(value))throw Error('Brain feed not configured');
 return `import sys,json
sys.path.insert(0,'/opt/brain-numeric')
sys.path.append('/home/ido/apps/trading-bot-postgres')
from brain.companion_feed import run
print(json.dumps(run('${channel}',${value},${since})))`;
}
module.exports={script};
