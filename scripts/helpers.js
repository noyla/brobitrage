const { readFileSync } = require('fs');

async function readJson(path) {
    // Load opportunities from json file
    let data = readFileSync(path);
    data = JSON.parse(data)
    console.log("Data: ", data);

    return data
}

module.exports = { readJson }