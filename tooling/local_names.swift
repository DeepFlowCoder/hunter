// Local name detection only. No network and no files containing transcript text.
import Foundation
import NaturalLanguage

let input = FileHandle.standardInput.readDataToEndOfFile()
guard let text = String(data: input, encoding: .utf8) else { exit(1) }
let tagger = NLTagger(tagSchemes: [.nameType])
tagger.string = text
var names = Set<String>()
tagger.enumerateTags(in: text.startIndex..<text.endIndex, unit: .word,
                     scheme: .nameType, options: [.omitWhitespace, .omitPunctuation, .joinNames]) { tag, range in
    if tag == .personalName || tag == .organizationName || tag == .placeName {
        names.insert(String(text[range]))
    }
    return true
}
let result = try JSONSerialization.data(withJSONObject: names.sorted())
FileHandle.standardOutput.write(result)
